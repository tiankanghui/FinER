import re
from decimal import Decimal, InvalidOperation, localcontext


FIELDS = {
    'profit': ('净利润', 'netprofit', 'netincome'),
    'equity': ('所有者权益合计', '股东权益合计', 'totalshareholdersequity', 'totalstockholdersequity', 'totalequity'),
    'inventory': ('存货', 'inventory'),
    'cost': ('营业成本', 'operatingcost', 'costofgoodssold'),
    'turnover': ('存货周转率', 'inventoryturnover'),
    'current_assets': ('流动资产合计', 'totalcurrentassets'),
    'current_liabilities': ('流动负债合计', 'totalcurrentliabilities'),
    'assets': ('资产总计', 'totalassets'),
    'revenue': ('营业收入', 'operatingrevenue'),
    'total_revenue': ('营业总收入', 'totaloperatingrevenue'),
    'receivables': ('应收账款', 'accountsreceivable'),
    'payables': ('应付账款', 'accountspayable'),
    'cash_cycle': ('现金循环周期', 'cashconversioncycle'),
}
TARGETS = (
    ('inventory_days', ('存货周转天数', 'inventoryturnoverdays', 'daysinventoryoutstanding')),
    ('inventory_turnover', ('存货周转率', 'inventoryturnover')),
    ('roe', ('净资产收益率', 'returnonequity')),
    ('quick_ratio', ('速动比率', 'quickratio')),
    ('current_ratio', ('流动比率', 'currentratio')),
    ('asset_turnover', ('总资产周转率', 'totalassetturnover', 'totalassetsturnover')),
)


def normalize(text):
    return re.sub(r'[^\w]', '', str(text).casefold())


def source_value(cell, header):
    text = str(cell).strip().replace(',', '').replace('−', '-')
    matches = re.findall(r'[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|[-+]?\.\d+', text)
    if len(matches) != 1:
        raise ValueError('Source cell does not identify a single numeric amount')
    value = Decimal(matches[0])
    if text.startswith('(') and text.endswith(')'):
        value = -abs(value)
    unit = text.casefold()
    if not re.search(r'元|dollar|yuan|million|billion|thousand|[$€£%]|shares', unit):
        unit += ' ' + str(header).casefold()
    if '%' in unit or 'shares' in unit:
        raise ValueError('A monetary input cannot be a percentage or share quantity')
    scale = Decimal(1)
    for pattern, factor in ((r'亿|billion', '100000000'), (r'百万|million', '1000000'), (r'万', '10000'), (r'thousand', '1000')):
        if re.search(pattern, unit):
            scale = Decimal(factor)
            if 'billion' in unit:
                scale = Decimal('1000000000')
            break
    currencies = set()
    for pattern, currency in ((r'人民币|yuan|cny|rmb', 'CNY'), (r'美元|\busd\b|us\$', 'USD'),
                              (r'港元|港币|\bhkd\b|hk\$|hong\s*kong', 'HKD'),
                              (r'欧元|\beur\b|euros?|€', 'EUR'), (r'英镑|\bgbp\b|pounds?|£', 'GBP'),
                              (r'日元|\bjpy\b|yen', 'JPY')):
        if re.search(pattern, unit):
            currencies.add(currency)
    if not currencies:
        if re.search(r'元|￥|人民币|yuan|cny|rmb',unit):
            currencies.add('CNY')
        elif re.search(r'\bdollars?\b|\$',unit):
            currencies.add('USD')
    elif 'CNY' in currencies and '$' in unit:
        currencies.add('USD')
    if len(currencies) > 1:
        raise ValueError('Source currency is ambiguous')
    result = value * scale
    if not result.is_finite() or abs(result) > Decimal('1e60'):
        raise ValueError('Unbounded source amount')
    return result, next(iter(currencies), None)


def indexed_cells(source, question):
    lines = source.splitlines()
    header = []
    entities = set()
    cells = {}
    for position, line in enumerate(lines):
        if not line.strip().startswith('|') or not line.strip().endswith('|'):
            header = []
            continue
        row = [value.strip() for value in line.strip()[1:-1].split('|')]
        if all(re.fullmatch(r':?\s*-{2,}\s*:?', value) for value in row):
            continue
        if position + 1 < len(lines) and re.fullmatch(r'\s*\|[\s:|\-]+\|\s*', lines[position + 1]):
            header = row
            continue
        if not header or len(header) != len(row):
            continue
        identities = [value for column, value in zip(header,row) if normalize(column) in ('stockname','stockcode','股票简称','股票代码')]
        if not any(len(normalize(identity)) >= 2 and normalize(identity) in normalize(question) for identity in identities):
            continue
        entities.add(tuple(sorted(normalize(identity) for identity in identities)))
        for column, cell in zip(header,row):
            years = re.findall(r'(?:19|20)\d{2}', column)
            if len(years) != 1 or re.search(r'季度|quarter|\bq[1-4]\b',column,re.I):
                continue
            compact_dates = re.findall(r'(?:19|20)\d{6}',column)
            if compact_dates and any(not date.endswith('1231') for date in compact_dates):
                continue
            label = normalize(re.sub(r'(?:19|20)\d{2}1231','',column).replace(years[0],''))
            for marker in ('annualreport','年报','年度','年末','年'):
                label = label.replace(marker,'')
            field = next((name for name,aliases in FIELDS.items() if label in aliases),None)
            if field is None:
                continue
            amount, currency = source_value(cell,column)
            key = field,int(years[0])
            if key in cells and (cells[key]['amount'],cells[key]['currency']) != (amount,currency):
                raise ValueError('Conflicting source cells for the same entity, metric and period')
            cells[key] = {'amount':amount,'currency':currency,'column':column,'quote':cell,'entity':identities}
            if len(cells) > 256:
                raise ValueError('Source catalog exceeds safety limit')
    if len(entities) != 1:
        raise ValueError('Question does not uniquely identify one source entity')
    return cells


def solve(source):
    question = re.search(r'###\s*<(?:User Question|用户问题)>\s*\n(.*?)(?=\n\s*###|\Z)',source,re.I|re.S)
    formula = re.search(r'###\s*<(?:Formula List|公式列表)>\s*\n(.*?)(?=\n\s*###|\Z)',source,re.I|re.S)
    if question is None or formula is None:
        return None
    question,formula = question.group(1),formula.group(1)
    if re.search(r'假设|如果|若|assuming|suppose|\bif\b|季度|quarter|\bq[1-4]\b|定义|definition|meaning',question,re.I):
        return None
    if re.search(r'(?<!\d)(?:[1-9]|1[01])月|\b(?:january|february|march|april|june|july|august|september|october|november)\b',question,re.I):
        return None
    years = set(re.findall(r'(?:19|20)\d{2}',question))
    if len(years) != 1 or re.search(r'季度|quarter|\bq[1-4]\b',question,re.I):
        return None
    target = next((name for name,aliases in TARGETS if any(alias in normalize(question) for alias in aliases)),None)
    aliases = dict(TARGETS).get(target,())
    if target is None or not any(alias in normalize(formula) for alias in aliases):
        return None
    definitions = list(re.finditer(r'(?m)^\s*[^\n=]{1,120}\s*=',formula))
    body = None
    for position, definition in enumerate(definitions):
        if not any(alias in normalize(definition.group()) for alias in aliases):
            continue
        end = definitions[position+1].start() if position+1 < len(definitions) else len(formula)
        body = formula[definition.end():end]
        break
    if body is None or '/' not in body and '\\frac' not in body:
        return None
    if re.search(r'加权|weighted|年化|annualized',body,re.I):
        return None
    required = {'roe':('profit','equity'), 'inventory_days':('turnover',), 'inventory_turnover':('cost','inventory'),
                'current_ratio':('current_assets','current_liabilities'), 'quick_ratio':('current_assets','inventory','current_liabilities'),
                'asset_turnover':('revenue','assets')}[target]
    normalized_body = normalize(body)
    formula_fields = dict(FIELDS, equity=('股东权益','所有者权益','shareholdersequity','stockholdersequity','ownersequity'), assets=('总资产','totalassets'))
    if any(not any(alias in normalized_body for alias in formula_fields[field]) for field in required):
        return None
    if target == 'quick_ratio' and '-' not in body and '−' not in body:
        return None
    if target not in ('inventory_days','inventory_turnover') and re.search(r'\d',body):
        return None
    try:
        cells = indexed_cells(source,question)
        year = int(next(iter(years)))
        used = []

        def read(field,period):
            entry = cells[(field,period)]
            used.append(entry)
            return entry['amount']

        def average(field):
            return (read(field,year-1)+read(field,year))/2

        with localcontext() as context:
            context.prec = 40
            if target == 'roe':
                if not re.search(r'平均股东权益|平均所有者权益|average\s+(?:shareholders?|stockholders?|owners?)\W*\s*equity',body,re.I):
                    return None
                result = read('profit',year)/average('equity')
            elif target in ('inventory_days','inventory_turnover'):
                if ('turnover',year) in cells:
                    result = read('turnover',year)
                    if used[-1]['currency'] is not None:
                        return None
                elif all(key in cells for key in (('cost',year),('inventory',year-1),('inventory',year))):
                    result = read('cost',year)/average('inventory')
                elif target == 'inventory_days' and all(key in cells for key in (('cash_cycle',year),('receivables',year-1),('receivables',year),('payables',year-1),('payables',year),('revenue',year),('cost',year))):
                    cycle = re.search(r'(?:\\text\{)?(?:现金循环周期|Cash Conversion Cycle)(?:\})?\s*=([^\n]+)',formula,re.I)
                    if cycle is None or '+' not in cycle.group(1) or '-' not in cycle.group(1) or cycle.group(1).find('+') > cycle.group(1).find('-'):
                        return None
                    normalized_cycle = normalize(cycle.group(1))
                    cycle_terms = [normalized_cycle.find(term) for term in ('应收账款周转天数','存货周转天数','应付账款周转天数')]
                    if any(position < 0 for position in cycle_terms) or cycle_terms != sorted(cycle_terms):
                        return None
                    if '平均应收账款' not in formula or '平均应付账款' not in formula:
                        return None

                    def source_days(aliases):
                        normalized = normalize(formula)
                        positions = [normalized.find(alias) for alias in aliases if alias in normalized]
                        if not positions:
                            raise ValueError('Required day-count formula is absent')
                        position = min(positions)
                        digits = re.search(r'\d+',normalized[position:position+80])
                        if digits is None or digits.group() not in ('360','365'):
                            raise ValueError('Day-count definition is not supported')
                        return Decimal(digits.group())

                    received_days = source_days(('应收账款周转天数','accountsreceivabledays','receivablesturnoverdays'))*average('receivables')/read('revenue',year)
                    payable_days = source_days(('应付账款周转天数','accountspayabledays','payablesturnoverdays'))*average('payables')/read('cost',year)
                    inventory_days = read('cash_cycle',year)-received_days+payable_days
                    days = re.search(r'360|365',body)
                    if days is None:
                        return None
                    result = Decimal(days.group())/inventory_days
                else:
                    return None
                if target == 'inventory_days':
                    days = re.search(r'360|365',body)
                    if days is None:
                        return None
                    result = Decimal(days.group())/result
            elif target == 'current_ratio':
                result = read('current_assets',year)/read('current_liabilities',year)
            elif target == 'quick_ratio':
                result = (read('current_assets',year)-read('inventory',year))/read('current_liabilities',year)
            elif target == 'asset_turnover':
                if not re.search(r'平均总资产|average\s+total\s+assets',body,re.I):
                    return None
                result = read('revenue',year)/average('assets')
            else:
                return None
            currencies = {entry['currency'] for entry in used if entry['currency'] is not None}
            if len(currencies) > 1 or not result.is_finite() or abs(result) > Decimal('1e60'):
                return None
            answer = format(result.quantize(Decimal('0.0001')),'f').rstrip('0').rstrip('.')
        evidence = [{key:value for key,value in entry.items() if key!='amount'} | {'base_amount':str(entry['amount'])} for entry in used]
        return {'answer':answer or '0','metric':target,'year':year,'source_cells':evidence,
                'source_formula_selected':True,'no_foreign_exchange_assumed':True}
    except (ValueError,KeyError,ArithmeticError,InvalidOperation,TypeError):
        return None
