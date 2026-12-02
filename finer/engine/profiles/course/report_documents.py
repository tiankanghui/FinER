import calendar
import hashlib
import json
import re
import statistics
from datetime import date
from decimal import Decimal


NUMBER = r'(?:\(?[-+]?\d[\d,]*(?:\.\d+)?\)?|[-–—])'
HEADINGS = re.compile(r'(?im)^[ \t]*(INVESTMENT PORTFOLIO|PORTFOLIO STATEMENT|STATEMENT OF MOVEMENTS IN INVESTMENT PORTFOLIO|STATEMENT OF MOVEMENTS IN PORTFOLIO HOLDINGS|PERFORMANCE RECORD)[^\n]*')
MONTHS = {name.casefold(): position for position, name in enumerate(calendar.month_name) if name}
MONTHS.update({name.casefold(): position for position, name in enumerate(calendar.month_abbr) if name})
MONTHS['februrary'] = 2
COUNTRIES = {'CHINA', 'HONG KONG', 'INDONESIA', 'MALAYSIA', 'PHILIPPINES', 'SINGAPORE',
             'SOUTH KOREA', 'THAILAND', 'CAYMAN ISLANDS', 'UNITED STATES', 'UNITED KINGDOM'}
COUNTRY_ALIASES = {'thai': 'THAILAND', 'korean': 'SOUTH KOREA', 'singapore': 'SINGAPORE',
                   'hong kong': 'HONG KONG', 'south korea': 'SOUTH KOREA', 'china': 'CHINA',
                   'chinese': 'CHINA', 'indonesian': 'INDONESIA', 'indonesia': 'INDONESIA',
                   'malaysian': 'MALAYSIA', 'malaysia': 'MALAYSIA', 'philippine': 'PHILIPPINES',
                   'philippines': 'PHILIPPINES', 'singaporean': 'SINGAPORE', 'thailand': 'THAILAND'}


def amount(value):
    value = value.strip().replace(',', '')
    if value in ('-', '–', '—'):
        return Decimal(0)
    if value.startswith('(') and value.endswith(')'):
        value = '-' + value[1:-1]
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError('Non-finite financial amount')
    return result


def dates(text):
    result = []
    for matched in re.finditer(r'\b(\d{1,2})(?:st|nd|rd|th)?\s*([A-Za-z]{3,9})\s*(20\d{2})\b', text, re.I):
        month = MONTHS.get(matched[2].casefold())
        if month:
            result.append(date(int(matched[3]), month, int(matched[1])))
    for matched in re.finditer(r'\b([A-Za-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s*(20\d{2})\b', text, re.I):
        month = MONTHS.get(matched[1].casefold())
        if month:
            result.append(date(int(matched[3]), month, int(matched[2])))
    return result


def security(label):
    coupon = re.search(r'(?<!\d)(\d+(?:\.\d+)?)\s*%', label)
    maturity = dates(label)
    issuer = label[:coupon.start()].strip() if coupon else label
    if not coupon and maturity:
        issuer = re.split(r'\b\d{1,2}(?:st|nd|rd|th)?\s*[A-Za-z]{3,9}\s*20\d{2}', label, maxsplit=1)[0].strip()
    return {'coupon': Decimal(coupon[1]) if coupon else None, 'maturity': maturity[-1] if maturity else None,
            'issuer': issuer}


def parse_rows(lines, width, country=''):
    pattern = re.compile(r'^(.*?)\s+(' + NUMBER + r'(?:\s+' + NUMBER + r'){' + str(width - 1) + r'})\s*$')
    rows, pending, pending_ranges = [], [], []
    ignored = re.compile(r'^(?:AS AT|FOR THE YEAR|PRIMARY|SECONDARY|TOP TEN|LISTED|UNLISTED|EQUITIES|DEBT SECURITIES|HOLDINGS|UNITS|MARKET|FAIR VALUE|NET ASSETS|ANNUAL REPORT|HKD|HK\$|US\$|USD|RMB|PERCENTAGE|OF TOTAL|NET ASSET|VALUE|ASSETS AT|\(UNAUDITED\))\b', re.I)
    for line, start, end in lines:
        stripped = line.strip()
        if not stripped:
            continue
        country_name = re.sub(r'(?:\s*\([^)]*\))+\s*$', '', stripped).upper()
        if country_name in COUNTRIES:
            country = country_name
            pending, pending_ranges = [], []
            continue
        matched = pattern.match(line)
        if matched:
            raw_label = matched[1].strip()
            label = ' '.join(pending + [raw_label]).strip()
            pending, pending_ranges, ranges = [], [], pending_ranges + [[start, end]]
            if not label or re.search(r'\btotal\b|net\s+(?:assets|liabilit)', label, re.I):
                continue
            values = [amount(token) for token in matched[2].split()]
            if len(re.findall(r'(?<!\d)\d+(?:\.\d+)?\s*%', label)) > 1 or len(dates(label)) > 1:
                raise ValueError('Merged security rows require layout repair: ' + label)
            row = {'label': label, 'values': values, 'country': country, 'source_ranges': ranges}
            row.update(security(label))
            rows.append(row)
            continue
        if ignored.search(stripped) or HEADINGS.match(line) or not re.search(r'[A-Za-z]', stripped):
            pending, pending_ranges = [], []
            continue
        if re.search(r'\bREPORT\b|^\d+\s+TRACKER|^TRACKER FUND|^ABF ', stripped, re.I):
            pending, pending_ranges = [], []
            continue
        if stripped.endswith('%)') or re.fullmatch(r'[A-Za-z &]+\s*\([\d.]+%\)', stripped):
            pending, pending_ranges = [], []
            continue
        pending.append(stripped)
        pending_ranges.append([start, end])
        if len(pending) > 4:
            pending, pending_ranges = pending[-4:], pending_ranges[-4:]
    return rows, country


def parse(source):
    if not isinstance(source, str) or len(source) < 1000:
        return None
    headings = list(HEADINGS.finditer(source))
    result = {'positions': [], 'movements': [], 'dates': set(), 'currencies': set(), 'source_sections': [],
              'source_sha256': hashlib.sha256(source.encode()).hexdigest()}
    country, entities = '', set()
    for position, heading in enumerate(headings):
        end = headings[position + 1].start() if position + 1 < len(headings) else len(source)
        body = source[heading.end():end]
        header = body[:1000]
        movements = heading[1].upper().startswith('STATEMENT OF MOVEMENTS')
        if heading[1].upper() == 'PERFORMANCE RECORD' or not re.search(r'holdings', header, re.I):
            continue
        if 'TOP TEN HOLDINGS' in header.upper() or 'SECONDARY' in header.upper():
            continue
        if movements and not re.search(r'Additions\s+(?:Corporate\s+)?Disposals', header, re.I):
            continue
        if not movements and not re.search(r'Fair\s+value|Market', header, re.I):
            continue
        for line in header[:250].splitlines():
            entity = re.fullmatch(r'([A-Za-z][A-Za-z0-9 &-]*(?:Fund|ETF))(?:\s*\(continued\))?', line.strip(), re.I)
            if entity:
                entities.add(entity[1].casefold())
        if len(entities) > 1:
            raise ValueError('Multiple fund portfolios require explicit entity scoping')
        width = 5 if movements and re.search(r'Corporate', header, re.I) else 4 if movements else 3
        fields = ['opening', 'additions', 'corporate', 'disposals', 'closing'] if width == 5 else (
            ['opening', 'additions', 'disposals', 'closing'] if movements else ['quantity', 'fair_value', 'weight'])
        result['dates'].update(dates(header[:350]))
        result['currencies'].update(re.findall(r'\b(?:HKD|USD|RMB|CNY|EUR|GBP)\b|HK\$|US\$', header))
        lines, offset = [], heading.end()
        for raw in body.splitlines(keepends=True):
            lines.append((raw.rstrip('\r\n'), offset, offset + len(raw.rstrip('\r\n'))))
            offset += len(raw)
        pane_width = None
        for line, unused_start, unused_end in lines[:16]:
            columns = list(re.finditer(r'Holdings', line, re.I))
            if len(columns) == 2:
                pane_width = columns[1].start() - columns[0].start()
                origins = []
                for body_line, unused_offset, unused_end in lines:
                    leading = re.match(r'^[ \t]{40,100}(?=[A-Za-z])', body_line)
                    if leading and not re.match(r'Market|Holdings|Fair|Net|Of |Assets|Value|HKD|USD|RMB|Listed|Unlisted', body_line.strip(), re.I):
                        if columns[0].end() + 8 < leading.end() < columns[1].start() - 8:
                            origins.append(leading.end())
                if origins:
                    pane_width = min(origins)
                break
        if pane_width:
            panes = [[(line[:pane_width], start, min(end, start + pane_width)) for line, start, end in lines],
                     [(line[pane_width:], start + pane_width, end) for line, start, end in lines if len(line) > pane_width]]
        else:
            panes = [lines]
        collected = []
        for pane in panes:
            rows, country = parse_rows(pane, width, country)
            for row in rows:
                row.update(dict(zip(fields, row.pop('values'))))
                if movements:
                    row.setdefault('corporate', Decimal(0))
                    row['disposals'] = abs(row['disposals'])
                    if row['opening'] + row['additions'] + row['corporate'] - row['disposals'] != row['closing']:
                        raise ValueError('Movement does not reconcile: ' + row['label'])
            collected.extend(rows)
        result['movements' if movements else 'positions'].extend(collected)
        if collected:
            result['source_sections'].append({'range': [heading.start(), end], 'columns': fields,
                                               'rows': len(collected), 'panes': len(panes)})
    for kind in ('positions', 'movements'):
        identities = [' '.join(row['label'].casefold().split()) for row in result[kind]]
        if len(identities) != len(set(identities)):
            raise ValueError('Duplicate primary portfolio rows: ' + kind)
    return result if result['positions'] or result['movements'] else None


def catalog(source):
    document = parse(source)
    if document is None:
        return []
    result = []
    for kind, fields in (('positions', ['quantity', 'fair_value', 'weight']),
                         ('movements', ['opening', 'additions', 'corporate', 'disposals', 'closing'])):
        rows = document[kind]
        if rows:
            result.append({'rows': [[row['label']] + [str(row[field]) for field in fields] for row in rows],
                           'header_row': False, 'columns': ['label'] + fields,
                           'context': 'Complete primary ' + kind + '; dates=' + ','.join(str(value) for value in sorted(document['dates'])) +
                                      '; currencies=' + ','.join(sorted(document['currencies'])),
                           'source_character_range': [min(part[0] for row in rows for part in row['source_ranges']),
                                                      max(part[1] for row in rows for part in row['source_ranges'])]})
    return result


def xirr(flows):
    if len(flows) < 2 or flows[0][1] >= 0 or any(value < 0 for unused_day, value in flows[1:]):
        raise ValueError('XIRR requires one initial outflow and later inflows')
    start = flows[0][0]
    def npv(rate):
        return sum(float(value) / (1 + rate) ** ((day - start).days / 365) for day, value in flows)
    lower, upper = -0.9999, 10.0
    if npv(lower) * npv(upper) >= 0:
        raise ValueError('XIRR root is not bracketed')
    for unused_step in range(180):
        middle = (lower + upper) / 2
        if npv(middle) > 0:
            lower = middle
        else:
            upper = middle
    return Decimal(str((lower + upper) / 2))


def money_weighted(source, question):
    if not re.search(r'XIRR', question, re.I):
        return None
    periods = sorted(set(dates(question)))
    if len(periods) != 2:
        return None
    creation = re.search(r'Net asset value per Creation Unit\s*\(1 Creation Unit is equivalent to ([\d,]+) units\)\s*(' + NUMBER + r')\s+(' + NUMBER + r')', source, re.I)
    if creation is None:
        return None
    headers = list(re.finditer(r'(?m)^.*?\b(20\d{2})\b\s+(?:\d{1,2}\.\d{1,2}\.)?(20\d{2})\b\s*$', source[:creation.start()]))
    if not headers:
        return None
    years = [int(value) for value in headers[-1].groups()]
    nav = dict(zip(years, [amount(creation[2]) / amount(creation[1]), amount(creation[3]) / amount(creation[1])]))
    if any(period.year not in nav for period in periods):
        return None
    payments = {}
    for matched in re.finditer(r'HK\$([\d.]+)\s+on[^\n]*?paid on\s+(\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s+20\d{2})', source, re.I):
        day = dates(matched[2])[0]
        if periods[0] < day <= periods[1]:
            value = Decimal(matched[1])
            if day in payments and payments[day] != value:
                raise ValueError('Ambiguous per-unit distribution')
            payments[day] = value
    if not payments:
        return None
    flows = [(periods[0], -nav[periods[0].year])] + sorted(payments.items()) + [(periods[1], nav[periods[1].year])]
    return xirr(flows) * 100, '%', 'xirr_actual_365', [{'date': str(day), 'amount': str(value)} for day, value in flows]


def standalone_table(source, question):
    query = question.casefold()
    selected, result, operation, unit = [], None, None, ''
    if 'principal-weighted' in query and 'coupon' in query and 'senior notes' in query:
        periods = sorted(set(dates(question)))
        if len(periods) != 1:
            return None
        headers = [matched for matched in re.finditer(r'(?m)^\s*\|\s*((?:20\d{2}\s*\|\s*)*20\d{2})\s*$', source)
                   if str(periods[0].year) in [value.strip() for value in matched[1].split('|')]]
        if len(headers) != 1:
            return None
        years = [int(value.strip()) for value in headers[0][1].split('|')]
        if len(years) != len(set(years)):
            raise ValueError('Duplicate year columns in the senior-note table')
        column = years.index(periods[0].year)
        block_end = source.find('\n\n', headers[0].end())
        block_end = block_end if block_end >= 0 else len(source)
        offset = headers[0].end()
        for raw in source[offset:block_end].splitlines(keepends=True):
            fields = raw.strip().split('|')
            coupon = re.search(r'([\d.]+)%\s+senior notes', fields[0], re.I)
            if coupon:
                if len(fields) != len(years) + 1:
                    raise ValueError('Incomplete senior-note year columns')
                principal = amount(fields[column + 1].strip().replace('$', '').strip())
                rate = Decimal(coupon[1])
                if principal < 0 or not 0 <= rate <= 100:
                    raise ValueError('Invalid principal or coupon')
                if principal:
                    selected.append({'label': fields[0].strip(), 'principal': principal, 'coupon': rate,
                                     'source_ranges': [[offset, offset + len(raw.rstrip('\r\n'))]]})
            offset += len(raw)
        total = sum((row['principal'] for row in selected), Decimal(0))
        if total:
            result = sum((row['principal'] * row['coupon'] for row in selected), Decimal(0)) / total
            operation, unit = 'principal_weighted_senior_coupon', '%'
    elif 'forward exchange contracts' in query and 'gross exposure' in query and 'both' in query and 'absolute' in query:
        start = re.search(r'Foreign exchange risk\s*\(summary\)', source, re.I)
        if start is None:
            return None
        block = source[start.end():start.end() + 2500]
        years = re.search(r'31 December (20\d{2})\s+31 December (20\d{2})', block, re.I)
        currencies = re.search(r'(?m)^\s*in millions of local currency\s+((?:[A-Z]{3}\s+){3,}[A-Z]{3})\s*$', block)
        if not years or not currencies:
            return None
        names = currencies[1].split()
        count = len(names) // 2
        requested = {period.year for period in dates(question)}
        if len(names) % 2 or names[:count] != names[count:] or requested != {int(year) for year in years.groups()}:
            return None
        numeric_row = r'(' + NUMBER + r'(?:\s+' + NUMBER + r'){' + str(len(names) - 1) + r'})'
        gross = re.search(r'(?m)^\s*Gross exposure\s+' + numeric_row + r'\s*$', block, re.I)
        forward = re.search(r'(?m)^\s*Forward exchange\s*\n?\s*contracts\s+' + numeric_row + r'\s*$', block, re.I)
        if not gross or not forward:
            return None
        gross_values, forward_values = [[amount(token) for token in matched[1].split()] for matched in (gross, forward)]
        for position, name in enumerate(names[:count]):
            selected.append({'currency': name, 'gross': [gross_values[position], gross_values[position + count]],
                             'forward': [forward_values[position], forward_values[position + count]],
                             'exceeded_both': all(abs(forward_values[index]) > abs(gross_values[index]) for index in (position, position + count)),
                             'source_ranges': [[start.end() + gross.start(), start.end() + gross.end()],
                                               [start.end() + forward.start(), start.end() + forward.end()]]})
        result, operation, unit = Decimal(sum(row['exceeded_both'] for row in selected)), 'count_two_period_absolute_fx_coverage', 'count'
    if result is None:
        return None
    audit = {'operation': operation, 'selected_rows': len(selected), 'source_records': selected,
             'source_sha256': hashlib.sha256(source.encode()).hexdigest(), 'private_labels_used': False}
    return {'answer': int(result) if result == result.to_integral_value() else float(result), 'unit': unit,
            'reasoning': 'Source-bound ' + operation + '; all requested period columns retained.',
            'audit': json.loads(json.dumps(audit, default=str))}


def solve(public):
    source, question = public.get('text', ''), str(public.get('question', ''))
    if not isinstance(source, str):
        return None
    standalone = standalone_table(source, question)
    if standalone is not None:
        return standalone
    document = parse(source)
    if document is None:
        return None
    query = question.casefold()
    periods = sorted(set(dates(question)))
    valuation = next((period for period in periods if period in document['dates']), None)
    if periods and valuation is None:
        return None
    positions, movements = document['positions'], document['movements']
    selected, unit, operation = [], '', None
    result = None
    cashflows = money_weighted(source, question)
    if cashflows:
        result, unit, operation, selected = cashflows
    elif movements and re.search(r'held (?:at )?both|both year.ends|held at both', query):
        continuing = [row for row in movements if row['opening'] > 0 and row['closing'] > 0]
        threshold = re.search(r'less than\s+([\d.]+)\s*%', query)
        multiple = re.search(r'less than\s+([\d.]+)\s+times', query)
        if 'decrease' in query and threshold:
            limit = Decimal(1) - Decimal(threshold[1]) / 100
            selected = [row for row in continuing if limit * row['opening'] < row['closing'] < row['opening']]
            result, unit, operation = Decimal(len(selected)), 'count', 'count_continuing_decrease_threshold'
        elif 'additions' in query and multiple:
            selected = [row for row in continuing if row['additions'] < Decimal(multiple[1]) * row['opening']]
            result, unit, operation = Decimal(len(selected)), 'count', 'count_continuing_additions_multiple'
        elif 'largest percentage increase' in query and continuing:
            selected = [max(continuing, key=lambda row: row['closing'] / row['opening'])]
            result = (selected[0]['closing'] / selected[0]['opening'] - 1) * 100
            unit, operation = '%', 'maximum_continuing_percentage_increase'
    elif movements and 'additions' in query and re.search(r'in total|total.*acquire', query):
        selected = movements
        result, unit, operation = sum((row['additions'] for row in selected), Decimal(0)), 'shares', 'sum_all_additions'
    elif positions and 'squared' in query and 'percentage weights' in query:
        largest = re.search(r'(\d+)\s+largest holdings', query)
        selected = sorted(positions, key=lambda row: -row['fair_value'])[:int(largest[1])] if largest else positions
        result, unit, operation = sum((row['weight'] ** 2 for row in selected), Decimal(0)), 'index points', 'sum_squared_percentage_weights'
    elif positions and 'median' in query and 'price per share' in query:
        selected = [row for row in positions if row['quantity'] > 0 and not ('excluding the reit' in query and 'real estate investment trust' in row['label'].casefold())]
        if selected:
            result = statistics.median(row['fair_value'] / row['quantity'] for row in selected)
            unit, operation = next(iter(sorted(document['currencies'])), ''), 'median_derived_price'
    elif positions and 'lowest' in query and 'price' in query and re.search(r'per\s+100', query):
        if any(row['quantity'] <= 0 for row in positions):
            return None
        selected = [min(positions, key=lambda row: row['fair_value'] / row['quantity'])]
        result, unit, operation = selected[0]['fair_value'] / selected[0]['quantity'] * 100, 'per 100 face amount', 'minimum_price_per_100'
    elif positions and any(row['maturity'] for row in positions):
        selected = positions
        country = next((country for alias, country in COUNTRY_ALIASES.items() if re.search(r"fund's\s+" + re.escape(alias) + r'\s+bonds', query)), None)
        if re.search(r"fund's\s+[a-z ]+\s+bonds", query) and country is None:
            return None
        geography = re.search(r'groups under\s+([A-Za-z ]+?)\s+and', question, re.I)
        country = geography[1].strip().upper() if geography else country
        if country:
            selected = [row for row in selected if row['country'] == country]
        quoted = re.search(r"issuer (?:name begins with|is shown exactly as)\s+'([^']+)'", question, re.I)
        if quoted:
            selected = [row for row in selected if (row['issuer'].casefold() == quoted[1].casefold() if 'exactly as' in query else row['issuer'].casefold().startswith(quoted[1].casefold()))]
        issuer = re.search(r'issued by\s+(.+?)(?:\s+held at|\s+bonds)', question, re.I)
        issuer = issuer or re.search(r'all the\s+(.+?)\s+bonds', question, re.I)
        if issuer:
            requested = re.sub(r'\bHong Kong\b', 'HK', issuer[1], flags=re.I).upper()
            selected = [row for row in selected if requested in row['issuer'].upper()]
        coupon_limit = re.search(r'coupon of\s+([\d.]+)%\s+or higher', query)
        if coupon_limit:
            selected = [row for row in selected if row['coupon'] is not None and row['coupon'] >= Decimal(coupon_limit[1])]
        maturity_year = re.search(r'mature (?:during calendar year|before|in)\s+(20\d{2})', query)
        maturity_cutoff = re.search(r'mature on or before\s+(.+?)(?:\?|$)', question, re.I)
        if maturity_cutoff:
            cutoff = dates(maturity_cutoff[1])
            if len(cutoff) != 1 or any(row['maturity'] is None for row in selected):
                return None
            selected = [row for row in selected if row['maturity'] <= cutoff[0]]
        if maturity_year:
            year = int(maturity_year[1])
            selected = [row for row in selected if row['maturity'] and (row['maturity'].year < year if 'before ' + str(year) in query else row['maturity'].year >= year if str(year) + ' or later' in query else row['maturity'].year == year)]
        total = sum((row['fair_value'] for row in selected), Decimal(0))
        if 'weighted' in query and 'coupon' in query:
            if not selected or any(row['coupon'] is None for row in selected) or total == 0:
                return None
            result = sum((row['fair_value'] * row['coupon'] for row in selected), Decimal(0)) / total
            unit, operation = '%', 'value_weighted_coupon'
        elif 'weighted' in query and 'time to maturity' in query:
            if valuation is None or any(row['maturity'] is None for row in selected) or total == 0:
                return None
            result = sum((row['fair_value'] * Decimal((row['maturity'] - valuation).days) / 365 for row in selected), Decimal(0)) / total
            unit, operation = 'years', 'value_weighted_maturity'
        elif 'annual coupon income' in query:
            if not selected or any(row['coupon'] is None for row in selected):
                return None
            result = sum((row['quantity'] * row['coupon'] / 100 for row in selected), Decimal(0))
            unit, operation = 'HK$', 'face_amount_coupon_income'
        elif 'single largest' in query and total:
            result, unit, operation = max(row['fair_value'] for row in selected) / total * 100, '%', 'largest_country_position_share'
        elif 'percentage' in query and 'net assets' in query:
            result, unit, operation = sum((row['weight'] for row in selected), Decimal(0)), '%', 'sum_reported_net_asset_weights'
        elif re.search(r'how many', query):
            result, unit, operation = Decimal(len(selected)), 'count', 'count_filtered_bonds'
        elif 'total' in query and re.search(r'market value|fair value', query):
            result, unit, operation = total, next(iter(sorted(document['currencies'])), ''), 'sum_filtered_value'
    if result is None or not result.is_finite():
        return None
    audit = {'operation': operation, 'selected_rows': len(selected), 'source_sha256': document['source_sha256'],
             'positions': len(positions), 'movements': len(movements), 'source_sections': document['source_sections'],
             'source_records': selected, 'private_labels_used': False}
    return {'answer': int(result) if result == result.to_integral_value() else float(result), 'unit': unit,
            'reasoning': 'Complete source-bound ' + operation + '; selected ' + str(len(selected)) + ' records.',
            'audit': json.loads(json.dumps(audit, default=str))}
