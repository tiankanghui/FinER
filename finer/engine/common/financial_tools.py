import json
import re
from decimal import Decimal, ROUND_CEILING, localcontext


SPECS = {
    'waterfall': {
        'capital': 'numeric, million generic currency',
        'proceeds': 'numeric, million generic currency, executed proceeds',
        'preferred_rate': 'rate as a fraction',
        'years': 'numeric years',
        'manager_fraction': 'rate as a fraction',
        'accrual': 'choice: compound or simple',
        'catch_up': 'choice: full or none, use the executed amendment',
        'advisory_fee': 'optional numeric, outside-waterfall million generic currency',
    },
    'repo': {
        'bonds': 'numeric bond count',
        'face_per_bond': 'numeric face currency per bond, not millions',
        'clean_quote': 'numeric quote per quote_basis face',
        'accrued_quote': 'numeric accrued interest per quote_basis face',
        'quote_basis': 'numeric face quotation basis',
        'financing': 'numeric initial financing in millions',
        'annual_rate': 'rate as a fraction',
        'days': 'numeric actual accrual days',
        'day_basis': 'numeric annual day-count denominator',
        'haircut': 'rate as a fraction, executed haircut',
        'trigger': 'numeric trigger in millions',
        'rounding_quantum': 'numeric upward-rounding quantum in millions',
        'call_mode': 'choice: full or excess; null if the contract does not specify',
    },
    'fx_wealth': {
        'initial_nav': 'numeric initial EUR NAV in millions',
        'initial_securities': 'optional numeric initial EUR securities in millions',
        'initial_cash': 'numeric surviving EUR idle cash in millions',
        'terminal_securities': 'numeric terminal EUR securities in millions',
        'dividends': 'numeric EUR cash dividend amount in millions',
        'opening_fx': 'numeric CNY per EUR opening spot',
        'terminal_fx': 'numeric CNY per EUR terminal spot',
        'forward_fx': 'numeric CNY per EUR contracted forward price',
        'notional': 'numeric executed EUR hedge notional in millions, not a hedge ratio',
        'hedge_fraction': 'optional rate, only when notional must be derived',
        'hedge_basis': 'optional choice: nav or securities; null if undefined',
        'direction': 'choice: sell or buy EUR',
        'dividend_treatment': 'choice: eur_terminal or converted_at_payment',
        'dividend_fx': 'optional numeric PAYMENT-date CNY per EUR; never substitute opening/terminal',
    },
    'barrier_average': {
        'shares': 'numeric share count',
        'premium': 'numeric initial premium in CNY',
        'fixings': 'numeric array, ONLY certified official observations',
        'weights': 'numeric array, executed averaging weights',
        'barrier': 'numeric barrier level',
        'activation': 'choice: any_below, any_at_or_below, all_below, or average_below',
        'strike': 'numeric payoff strike',
        'conversion': 'numeric contracted CNY per USD',
    },
    'eps_monthly': {
        'profit': 'numeric total annual profit in millions, includes nonrecurring gains',
        'preference_dividends': 'numeric in millions',
        'nonrecurring_gain': 'optional numeric in millions',
        'opening_shares': 'numeric opening ordinary shares in millions',
        'issued_shares': 'numeric issued pre-split-equivalent shares in millions',
        'issue_month': 'numeric month 1..12, January=1; use executed issue date',
        'repurchased_shares': 'numeric repurchased pre-split-equivalent shares in millions',
        'repurchase_month': 'numeric month 1..12',
        'split_factor': 'numeric retrospective multiplier',
        'split_application': 'choice: all_counts; only use this tool when this rule is explicit',
        'options': 'optional numeric option shares in millions, already post-split',
        'option_strike': 'optional numeric strike per share',
        'average_price': 'optional numeric annual AVERAGE price, not closing price',
        'convertible_principal': 'optional numeric in millions',
        'coupon': 'optional rate as a fraction',
        'tax_rate': 'optional rate as a fraction',
        'conversion_shares': 'optional numeric post-split shares in millions',
    },
}
CHOICES = {
    'accrual': {'compound', 'simple'}, 'catch_up': {'full', 'none'},
    'call_mode': {'full', 'excess'}, 'direction': {'sell', 'buy'},
    'dividend_treatment': {'eur_terminal', 'converted_at_payment'},
    'hedge_basis': {'nav', 'securities'}, 'split_application': {'all_counts'},
    'activation': {'any_below', 'any_at_or_below', 'all_below', 'average_below'},
}
RATES = {'preferred_rate', 'manager_fraction', 'annual_rate', 'haircut', 'hedge_fraction', 'coupon', 'tax_rate'}
MONTHS = {name: index + 1 for index, name in enumerate(
    ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
     'september', 'october', 'november', 'december'))}
RULE_PATTERNS = {
    'call_mode': {'full': r'(?:call|margin).{0,60}(?:cures?|covers?|equals?).{0,25}(?:full|entire).{0,25}(?:deficit|gap)|full.cure (?:call|rule|convention)',
                  'excess': r'(?:call|margin).{0,60}(?:covers?|equals?).{0,30}(?:excess|above.{0,15}trigger)|(?:uses?|applies?|is) excess.only'},
    'accrual': {'compound': r'compound(?:ed|ing)? annually|annual compounding',
                'simple': r'(?:preferred|preference|rate|return).{0,60}simple|simple (?:annual|interest|accrual)'},
    'catch_up': {'none': r'(?:remov\w*|without|no).{0,30}catch.up',
                 'full': r'(?:allocates?|pays?).{0,20}100%.{0,60}manager.{0,20}until|full catch.up'},
    'direction': {'sell': r'forward.{0,30}sells? EUR|sells? EUR.{0,40}forward',
                  'buy': r'forward.{0,30}buys? EUR|buys? EUR.{0,40}forward'},
    'dividend_treatment': {'eur_terminal': r'dividends?.{0,30}(?:stay|remain|held).{0,25}EUR.{0,30}(?:year.end|terminal)',
                           'converted_at_payment': r'dividends?.{0,35}(?:convert|converted).{0,35}(?:paid|payment|immediately)'},
    'activation': {'any_below': r'(?:at least one|any).{0,30}fixing.{0,25}strictly below',
                   'any_at_or_below': r'(?:at least one|any).{0,30}fixing.{0,25}(?:at or below|less than or equal)',
                   'all_below': r'all.{0,25}fixings?.{0,25}strictly below',
                   'average_below': r'(?:weighted )?average.{0,30}(?:strictly )?below'},
    'split_application': {'all_counts': r'(?:retrospectively|retrospective).{0,35}(?:multiply|adjust).{0,15}all ordinary share counts'},
}
FIELD_ANCHORS = {
    'capital': r'investor capital|original capital', 'proceeds': r'proceeds',
    'preferred_rate': r'preferred rate|preferred return|preference', 'years': r'years? later|years? elapsed',
    'manager_fraction': r'manager carry|manager share|manager fraction', 'advisory_fee': r'advisory fee',
    'bonds': r'bonds?', 'face_per_bond': r'face value|face per bond', 'clean_quote': r'clean quote',
    'accrued_quote': r'accrued interest', 'quote_basis': r'per.{0,10}face', 'financing': r'cash financing|financing principal',
    'annual_rate': r'annual accrual|annual rate', 'days': r'exactly.{0,10}days|accrual days',
    'day_basis': r'actual/|day.count', 'haircut': r'haircut', 'trigger': r'trigger|threshold',
    'rounding_quantum': r'round.{0,60}upward|rounding quantum', 'initial_nav': r'starts with|initial.{0,15}NAV',
    'initial_securities': r'split between|initial.{0,15}securities', 'initial_cash': r'idle cash',
    'terminal_securities': r'securities finish|terminal.{0,15}securities', 'dividends': r'dividends?',
    'opening_fx': r'initial.{0,15}spot|opening.{0,15}(?:spot|rate)', 'terminal_fx': r'terminal spot|terminal.{0,15}rate',
    'forward_fx': r'forward.{0,30}(?:at|price|rate)', 'notional': r'notional is|notional equals|executed notional',
    'dividend_fx': r'dividends?.{0,80}(?:paid|payment|convert)', 'shares': r'covers.{0,15}shares|share count',
    'premium': r'costs.{0,20}initially|premium', 'fixings': r'official|certificate', 'weights': r'weights',
    'barrier': r'activation.{0,80}below|barrier', 'strike': r'average.{0,80}-|strike',
    'conversion': r'contractual fixed|conversion rate', 'profit': r'total profit',
    'preference_dividends': r'preference dividends', 'nonrecurring_gain': r'nonrecurring gain',
    'opening_shares': r'opening ordinary shares', 'issued_shares': r'shares are issued|issued.{0,15}shares',
    'issue_month': r'(?:shares|cash).{0,30}issued|issue date', 'repurchased_shares': r'repurchased',
    'repurchase_month': r'repurchased', 'split_factor': r'retrospectively multiply|split factor',
    'options': r'options', 'option_strike': r'strike', 'average_price': r'annual average market price',
    'convertible_principal': r'convertible principal', 'coupon': r'coupon', 'tax_rate': r'tax',
    'conversion_shares': r'conversion adds',
}
CORE_TARGETS = {'waterfall': 'manager_carry', 'repo': 'cash_margin', 'fx_wealth': 'terminal_wealth',
                'barrier_average': 'net_profit', 'eps_monthly': 'basic_eps'}
NUMBER_TOKEN = r'(?:\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)'
NUMBER_CAPTURE = r'(?P<number>' + NUMBER_TOKEN + r')'
EXPLICIT_FIELDS = {
    'manager_fraction': [r'manager carry is ' + NUMBER_CAPTURE + r'%',
                         NUMBER_CAPTURE + r'% to (?:the )?manager'],
    'barrier': [r'(?:fixings?|fixing average).{0,25}(?:strictly below|at or below) ' + NUMBER_CAPTURE],
    'strike': [r'(?:weighted arithmetic |weighted )?average[^.;\n]{0,100}?-\s*' + NUMBER_CAPTURE + r'\s*,\s*0'],
    'issued_shares': [NUMBER_CAPTURE + r'(?: million)? shares are issued'],
    'repurchased_shares': [NUMBER_CAPTURE + r'(?: million)?(?: shares)? are repurchased'],
    'issue_month': [r'(?:cash )?shares are issued on(?: \d+)?\s+(?P<month>' + '|'.join(MONTHS) + r')\b'],
    'repurchase_month': [r'are repurchased on(?: \d+)?\s+(?P<month>' + '|'.join(MONTHS) + r')\b'],
}


def explicit_source_fields(kind, source, numeric_reader):
    result = {}
    for name, patterns in EXPLICIT_FIELDS.items():
        if name not in SPECS[kind]:
            continue
        candidates = []
        for pattern in patterns:
            for match in re.finditer(pattern, source, re.I):
                if 'month' in match.groupdict():
                    value = Decimal(MONTHS[match['month'].casefold()])
                else:
                    numbers = numeric_reader(match['number'])
                    if len(numbers) != 1:
                        continue
                    value = numbers[0] / 100 if name in RATES else numbers[0]
                candidates.append((match.start(), {'value': str(value), 'quote': match.group()}))
        if candidates:
            position, entry = max(candidates, key=lambda item: item[0])
            result[name] = entry
    return result


def target_selection(kind, source, question):
    if kind != 'barrier_average':
        return None
    direct_net = bool(re.search(r'net profit', question, re.I))
    direct_settlement = bool(re.search(r'cash settlement', question, re.I))
    if direct_net or direct_settlement:
        return {'targets': (['cash_settlement'] if direct_settlement else []) + (['net_profit'] if direct_net else []),
                'ambiguous': False, 'quote': ''}
    if not re.search(r'report amount', question, re.I):
        return None
    definitions = list(re.finditer(r'report amount means (?:CNY )?(net profit|cash settlement)[^.!?\n]*', source, re.I))
    if definitions:
        definition = definitions[-1]
        return {'targets': ['net_profit' if definition[1].casefold() == 'net profit' else 'cash_settlement'],
                'ambiguous': False, 'quote': definition.group()}
    offered = re.search(r'report fields[^.!?\n]*cash settlement[^.!?\n]*net profit[^.!?\n]*', source, re.I)
    if offered:
        return {'targets': ['cash_settlement', 'net_profit'], 'ambiguous': True, 'quote': offered.group()}
    return None


def supporting_quote(name, value, candidates, source, numeric_reader):
    matches = []
    for quote in candidates:
        if not isinstance(quote, str) or not quote or quote not in source:
            continue
        if isinstance(value, list):
            available = []
            for match in re.finditer(r'\[[^\[\]]+\]', quote):
                try:
                    available.append(json.loads(match.group()))
                except (ValueError, TypeError):
                    pass
            present = value in available
        else:
            try:
                number = Decimal(str(value))
                available = set(numeric_reader(quote))
                if name in ('issue_month', 'repurchase_month'):
                    available.update(Decimal(MONTHS[word.casefold()]) for word in
                                     re.findall(r'\b(?:' + '|'.join(MONTHS) + r')\b', quote, re.I))
                if name == 'strike' and re.search(r'average|payoff|settlement', quote, re.I):
                    available.update(abs(item) for item in numeric_reader(quote.replace(',', ' ')))
                present = number in available or (name in RATES and '%' in quote and number / 100 in available)
            except (ValueError, TypeError, ArithmeticError):
                present = False
        if not present:
            continue
        anchor = FIELD_ANCHORS.get(name)
        anchored = bool(anchor and re.search(anchor, quote, re.I))
        matches.append((int(anchored), source.rfind(quote), -len(quote), quote))
    if not matches:
        return None
    anchored, position, length, quote = max(matches)
    return quote if anchored or len(matches) == 1 else None


def resolved_rule(name, source):
    matches = []
    for sentence in re.split(r'(?<=[.!?])\s+|\n+', source):
        for choice, pattern in RULE_PATTERNS.get(name, {}).items():
            if re.search(pattern, sentence, re.I) and not re.search(r'not specified|undefined|not (?:compound|full.cure)', sentence, re.I):
                matches.append((source.rfind(sentence), choice, sentence))
    if not matches:
        return None
    position, choice, quote = max(matches)
    return {'value': choice, 'quote': quote}


def normalize_plan(plan, source, numeric_reader):
    plan = dict(plan)
    parameters = dict(plan.get('parameters', {}))
    quotes = plan.get('source_quotes', {})
    quote_pool = list(quotes) if isinstance(quotes, list) else list(quotes.values()) if isinstance(quotes, dict) else []
    quote_pool += [sentence for sentence in re.split(r'(?<=[.!?])\s+|\n+', source) if sentence.strip()]
    if not isinstance(quotes, dict):
        quotes = {}
    notes = []
    if 'assertions' in parameters:
        plan.setdefault('assertions', parameters.pop('assertions'))
    for name, entry in list(parameters.items()):
        if name not in SPECS.get(plan.get('tool'), {}) or entry is None:
            continue
        if not isinstance(entry, dict):
            entry = {'value': entry, 'quote': quotes.get(name)}
        else:
            entry = dict(entry)
            entry.setdefault('quote', entry.get('source_quote', entry.get('source', quotes.get(name))))
        if entry.get('quote') is None or not isinstance(entry.get('quote'), str) or entry['quote'] not in source:
            quote = supporting_quote(name, entry.get('value'), quote_pool, source, numeric_reader)
            if quote:
                notes.append({'field': name, 'normalization': 'Retrieved actual source span supporting the unchanged extracted value',
                              'before': entry.get('quote'), 'after': quote, 'semantic_binding_not_independently_verified': True})
                entry['quote'] = quote
        parameters[name] = entry
    for name in SPECS.get(plan.get('tool'), {}):
        if name not in CHOICES:
            continue
        inferred = resolved_rule(name, source)
        if inferred is not None:
            if parameters.get(name) != inferred:
                notes.append({'field': name, 'normalization': 'Resolved explicit source rule with last-stated amendment precedence',
                              'before': parameters.get(name), 'after': inferred})
            parameters[name] = inferred
    for name, entry in explicit_source_fields(plan['tool'], source, numeric_reader).items():
        if parameters.get(name) != entry:
            notes.append({'field': name, 'normalization': 'Read explicit financial field role from source; no answer or derived result supplied',
                          'before': parameters.get(name), 'after': entry})
        parameters[name] = entry
    plan['parameters'] = parameters
    return plan, notes


def tool_kind(source):
    if re.search(r'\bEPS\b|weighted denominator|preference dividends', source, re.I):
        return 'eps_monthly'
    if re.search(r'waterfall|catch-up', source, re.I):
        return 'waterfall'
    if re.search(r'haircut|cash.margin|collateral deficit', source, re.I):
        return 'repo'
    if re.search(r'forward|CNY/EUR|holding.period return', source, re.I):
        return 'fx_wealth'
    if re.search(r'fixing|cash.settled derivative', source, re.I):
        return 'barrier_average'
    return None


def bind_parameters(plan, source, numeric_reader):
    kind = plan.get('tool')
    if kind not in SPECS or not isinstance(plan.get('parameters'), dict):
        raise ValueError('Return the selected tool and parameters object')
    values, bindings, errors = {}, [], []
    for name, entry in plan['parameters'].items():
        if name not in SPECS[kind]:
            errors.append('Unknown parameter: ' + name)
            continue
        if entry is None:
            continue
        try:
            if not isinstance(entry, dict) or 'value' not in entry:
                raise ValueError('Use {value,quote} or null')
            quote = entry.get('quote')
            if isinstance(quote, str) and quote and quote not in source and len(quote) <= 1000:
                pattern = r'\s*'.join(re.escape(character) for character in quote if not character.isspace())
                matched = re.search(pattern, source, re.I) if pattern else None
                if matched is not None:
                    quote = matched.group()
            if not isinstance(quote, str) or not quote or quote not in source:
                raise ValueError('Quote must be an exact report substring, not the question or a paraphrase')
            value = entry['value']
            if name in CHOICES:
                if value not in CHOICES[name]:
                    raise ValueError('Use one of ' + ', '.join(sorted(CHOICES[name])))
            elif name in ('fixings', 'weights'):
                if not isinstance(value, list) or not value or len(value) > 128 or any(type(item) not in (int, float, str) for item in value):
                    raise ValueError('Expected a nonempty numeric array of at most 128 values')
                arrays = []
                for match in re.finditer(r'\[[^\[\]]+\]', quote):
                    try:
                        candidate = json.loads(match.group())
                        if isinstance(candidate, list):
                            arrays.append([Decimal(str(item)) for item in candidate])
                    except (ValueError, TypeError, ArithmeticError):
                        pass
                value = [Decimal(str(item)) for item in value if type(item) in (int, float, str)]
                if not value or value not in arrays or any(not item.is_finite() for item in value):
                    raise ValueError('Array must exactly match an ordered numeric source array')
                if name == 'fixings' and not re.search(r'official|certifi', quote, re.I):
                    raise ValueError('Include source certification, not only an unlabeled numeric array')
            else:
                if type(value) not in (int, float, str):
                    raise ValueError('Expected a finite source numeric value, never a formula')
                value = Decimal(str(value))
                available = set(numeric_reader(quote))
                if name == 'strike' and re.search(r'average|payoff|settlement', quote, re.I):
                    arithmetic_numbers = set(numeric_reader(quote.replace(',', ' ')))
                    if value >= 0 and -value in arithmetic_numbers:
                        available.add(value)
                if name in ('issue_month', 'repurchase_month'):
                    available.update(Decimal(MONTHS[word.casefold()]) for word in
                                     re.findall(r'\b(?:' + '|'.join(MONTHS) + r')\b', quote, re.I))
                    if value != value.to_integral() or not 1 <= value <= 12:
                        raise ValueError('Month index must be an integer 1..12')
                if name == 'split_factor' and re.search(r'for|:|/', quote) and len(available) == 2:
                    ordered = numeric_reader(quote)
                    if ordered[1] != 0:
                        available.add(ordered[0] / ordered[1])
                if name in RATES and value not in available and value / 100 in available and '%' in quote:
                    value /= 100
                if value not in available or not value.is_finite():
                    raise ValueError('Value must occur in its source quote; rates use fractional units')
                if name in RATES and not 0 <= value <= 1:
                    raise ValueError('Rate or fraction must lie between zero and one')
                if name in ('capital', 'proceeds', 'years', 'bonds', 'face_per_bond', 'quote_basis', 'day_basis',
                            'rounding_quantum', 'shares', 'premium', 'options', 'conversion_shares') and value < 0:
                    raise ValueError('This quantity cannot be negative')
            values[name] = value
            bindings.append({'parameter': name, 'value': display(value), 'quote': quote,
                             'literal_verified': True, 'semantic_binding_not_independently_verified': True})
        except (ValueError, TypeError, ArithmeticError) as exception:
            errors.append(name + ': ' + str(exception))
    return values, bindings, errors


def display(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list):
        return [display(item) for item in value]
    return value


def execute(plan, source, question, numeric_reader):
    plan, normalizations = normalize_plan(plan, source, numeric_reader)
    values, bindings, errors = bind_parameters(plan, source, numeric_reader)
    kind = plan['tool']
    metrics, unavailable, steps = {}, {}, []

    def add(name, unit, dependencies, formula, expression):
        missing = sorted(set(dependencies) - set(values) - set(metrics))
        if missing:
            unavailable[name] = missing
            return
        try:
            with localcontext() as context:
                context.prec = 40
                result = Decimal(formula())
            if not result.is_finite() or abs(result) > Decimal('1e60'):
                raise ValueError('Nonfinite or unbounded result')
            metrics[name] = {'name': name, 'unit': unit, 'result': str(result)}
            values[name] = result
            steps.append({'metric': name, 'expression': expression, 'result': str(result), 'dependencies': dependencies})
        except (ValueError, TypeError, ArithmeticError) as exception:
            errors.append(name + ': ' + str(exception))
            unavailable[name] = [str(exception)]

    def amount(name):
        return values[name]

    if kind == 'waterfall':
        add('capital_paid', 'million_generic', ['capital', 'proceeds'],
            lambda: min(amount('capital'), max(amount('proceeds'), 0)), 'min(capital,max(proceeds,0))')
        add('preferred_due', 'million_generic', ['capital', 'preferred_rate', 'years', 'accrual'],
            lambda: amount('capital') * (((1 + amount('preferred_rate')) ** amount('years') - 1)
                    if amount('accrual') == 'compound' else amount('preferred_rate') * amount('years')),
            'capital*((1+preferred_rate)**years-1) if compound else capital*preferred_rate*years')
        add('preferred_paid', 'million_generic', ['preferred_due', 'proceeds', 'capital_paid'],
            lambda: min(amount('preferred_due'), max(amount('proceeds') - amount('capital_paid'), 0)),
            'min(preferred_due,max(proceeds-capital_paid,0))')
        add('catch_up_paid', 'million_generic', ['catch_up', 'manager_fraction', 'proceeds', 'capital_paid', 'preferred_paid'],
            lambda: min(max(amount('proceeds') - amount('capital_paid') - amount('preferred_paid'), 0),
                        amount('preferred_paid') * amount('manager_fraction') / (1 - amount('manager_fraction')))
                    if amount('catch_up') == 'full' else Decimal(0),
            'min(remaining,preferred_paid*manager_fraction/(1-manager_fraction)) if full else 0')
        add('manager_carry', 'million_generic', ['catch_up_paid', 'proceeds', 'capital_paid', 'preferred_paid', 'manager_fraction'],
            lambda: amount('catch_up_paid') + max(amount('proceeds') - amount('capital_paid') -
                        amount('preferred_paid') - amount('catch_up_paid'), 0) * amount('manager_fraction'),
            'catch_up_paid+max(proceeds-capital_paid-preferred_paid-catch_up_paid,0)*manager_fraction')
        add('investor_distribution', 'million_generic', ['proceeds', 'manager_carry'],
            lambda: amount('proceeds') - amount('manager_carry'), 'proceeds-manager_carry')
        add('manager_total_receipts', 'million_generic', ['manager_carry', 'advisory_fee'],
            lambda: amount('manager_carry') + amount('advisory_fee'), 'manager_carry+advisory_fee')
    elif kind == 'repo':
        add('dirty_collateral', 'million_generic', ['bonds', 'face_per_bond', 'clean_quote', 'accrued_quote', 'quote_basis'],
            lambda: amount('bonds') * amount('face_per_bond') * (amount('clean_quote') + amount('accrued_quote')) /
                    amount('quote_basis') / 1000000, 'bonds*face_per_bond*(clean_quote+accrued_quote)/quote_basis/1000000')
        add('financing_obligation', 'million_generic', ['financing', 'annual_rate', 'days', 'day_basis'],
            lambda: amount('financing') * (1 + amount('annual_rate') * amount('days') / amount('day_basis')),
            'financing*(1+annual_rate*days/day_basis)')
        add('unrounded_full_deficit', 'million_generic', ['financing_obligation', 'dirty_collateral', 'haircut'],
            lambda: max(amount('financing_obligation') - amount('dirty_collateral') * (1 - amount('haircut')), 0),
            'max(financing_obligation-dirty_collateral*(1-haircut),0)')
        add('cash_margin', 'million_generic', ['unrounded_full_deficit', 'trigger', 'call_mode', 'rounding_quantum'],
            lambda: (((amount('unrounded_full_deficit') if amount('call_mode') == 'full' else
                    amount('unrounded_full_deficit') - amount('trigger')) / amount('rounding_quantum')).to_integral_value(
                    rounding=ROUND_CEILING) * amount('rounding_quantum'))
                    if amount('unrounded_full_deficit') > amount('trigger') else Decimal(0),
            'ceil((deficit if full else deficit-trigger)/quantum)*quantum if deficit>trigger else 0')
        add('residual_positive_deficit', 'million_generic', ['unrounded_full_deficit', 'cash_margin'],
            lambda: max(amount('unrounded_full_deficit') - amount('cash_margin'), 0), 'max(deficit-cash_margin,0)')
    elif kind == 'fx_wealth':
        if 'notional' not in values and 'hedge_basis' in values:
            basis = 'initial_nav' if amount('hedge_basis') == 'nav' else 'initial_securities'
            add('notional', 'million_EUR', [basis, 'hedge_fraction'],
                lambda: amount(basis) * amount('hedge_fraction'), 'hedge_basis_amount*hedge_fraction')
        add('hedge_notional', 'million_EUR', ['notional'], lambda: amount('notional'), 'notional')
        add('forward_pnl', 'million_CNY', ['forward_fx', 'terminal_fx', 'notional', 'direction'],
            lambda: (amount('forward_fx') - amount('terminal_fx')) * amount('notional') *
                    (1 if amount('direction') == 'sell' else -1), '(forward_fx-terminal_fx)*notional*direction_sign')
        treatment = values.get('dividend_treatment')
        dividend_dependencies = ['dividends', 'dividend_treatment'] + (
            ['dividend_fx'] if treatment == 'converted_at_payment' else ['terminal_fx'])
        add('dividend_cny', 'million_CNY', dividend_dependencies,
            lambda: amount('dividends') * amount('dividend_fx' if treatment == 'converted_at_payment' else 'terminal_fx'),
            'dividends*(payment_fx if converted_at_payment else terminal_fx)')
        add('terminal_wealth', 'million_CNY', ['terminal_securities', 'initial_cash', 'terminal_fx', 'dividend_cny', 'forward_pnl'],
            lambda: (amount('terminal_securities') + amount('initial_cash')) * amount('terminal_fx') +
                    amount('dividend_cny') + amount('forward_pnl'), '(terminal_securities+initial_cash)*terminal_fx+dividend_cny+forward_pnl')
        add('net_holding_period_return', 'ratio', ['terminal_wealth', 'initial_nav', 'opening_fx'],
            lambda: amount('terminal_wealth') / (amount('initial_nav') * amount('opening_fx')) - 1,
            'terminal_wealth/(initial_nav*opening_fx)-1')
        add('cny_hedged_return', 'ratio', ['net_holding_period_return'],
            lambda: amount('net_holding_period_return'), 'net_holding_period_return')
        add('eur_unhedged_return', 'ratio', ['terminal_securities', 'initial_cash', 'dividends', 'initial_nav'],
            lambda: (amount('terminal_securities') + amount('initial_cash') + amount('dividends')) / amount('initial_nav') - 1,
            '(terminal_securities+initial_cash+dividends)/initial_nav-1')
    elif kind == 'barrier_average':
        def weighted_average():
            if len(amount('fixings')) != len(amount('weights')) or any(weight < 0 for weight in amount('weights')):
                raise ValueError('Weights must align with all official fixings and be nonnegative')
            return sum(fixing * weight for fixing, weight in zip(amount('fixings'), amount('weights'))) / sum(amount('weights'))
        add('weighted_average', 'USD', ['fixings', 'weights'], weighted_average, 'sum(fixing*weight)/sum(weights)')
        def activated():
            mode, fixings, barrier = amount('activation'), amount('fixings'), amount('barrier')
            return Decimal(int({'any_below': min(fixings) < barrier,
                                'any_at_or_below': min(fixings) <= barrier,
                                'all_below': max(fixings) < barrier,
                                'average_below': amount('weighted_average') < barrier}[mode]))
        add('activated', 'boolean', ['activation', 'fixings', 'barrier', 'weighted_average'], activated,
            'compare EACH official fixing with barrier for any/all, weighted mean only for average_below')
        add('cash_settlement', 'CNY', ['activated', 'weighted_average', 'strike', 'shares', 'conversion'],
            lambda: amount('activated') * max(amount('weighted_average') - amount('strike'), 0) * amount('shares') * amount('conversion'),
            'activated*max(weighted_average-strike,0)*shares*conversion')
        add('net_profit', 'CNY', ['cash_settlement', 'premium'],
            lambda: amount('cash_settlement') - amount('premium'), 'cash_settlement-premium')
    elif kind == 'eps_monthly':
        add('ordinary_earnings', 'million_generic', ['profit', 'preference_dividends'],
            lambda: amount('profit') - amount('preference_dividends'), 'profit-preference_dividends')
        add('corrected_weighted_shares', 'million_shares',
            ['opening_shares', 'issued_shares', 'issue_month', 'repurchased_shares', 'repurchase_month', 'split_factor', 'split_application'],
            lambda: (amount('opening_shares') + amount('issued_shares') * (13 - amount('issue_month')) / 12 -
                     amount('repurchased_shares') * (13 - amount('repurchase_month')) / 12) * amount('split_factor'),
            '(opening+issued*(13-issue_month)/12-repurchased*(13-repurchase_month)/12)*split_factor')
        add('basic_eps', 'generic_per_share', ['ordinary_earnings', 'corrected_weighted_shares'],
            lambda: amount('ordinary_earnings') / amount('corrected_weighted_shares'), 'ordinary_earnings/weighted_shares')
        add('total_basic_eps', 'generic_per_share', ['basic_eps'], lambda: amount('basic_eps'), 'basic_eps')
        add('gain_excluded_basic_eps', 'generic_per_share', ['ordinary_earnings', 'nonrecurring_gain', 'corrected_weighted_shares'],
            lambda: (amount('ordinary_earnings') - amount('nonrecurring_gain')) / amount('corrected_weighted_shares'),
            '(ordinary_earnings-nonrecurring_gain)/weighted_shares')
        add('option_incremental_shares', 'million_shares', ['options', 'option_strike', 'average_price'],
            lambda: amount('options') * max(1 - amount('option_strike') / amount('average_price'), 0),
            'options*max(1-strike/annual_average_price,0)')
        add('options_only_eps', 'generic_per_share', ['ordinary_earnings', 'corrected_weighted_shares', 'option_incremental_shares'],
            lambda: amount('ordinary_earnings') / (amount('corrected_weighted_shares') + amount('option_incremental_shares')),
            'ordinary_earnings/(weighted_shares+option_incremental_shares)')
        add('conversion_eps', 'generic_per_share', ['ordinary_earnings', 'corrected_weighted_shares', 'option_incremental_shares',
                                                 'convertible_principal', 'coupon', 'tax_rate', 'conversion_shares'],
            lambda: (amount('ordinary_earnings') + amount('convertible_principal') * amount('coupon') * (1 - amount('tax_rate'))) /
                    (amount('corrected_weighted_shares') + amount('option_incremental_shares') + amount('conversion_shares')),
            '(ordinary_earnings+principal*coupon*(1-tax))/(weighted_shares+option_incremental_shares+conversion_shares)')
        add('diluted_eps', 'generic_per_share', ['conversion_eps', 'options_only_eps'],
            lambda: min(amount('options_only_eps'), amount('conversion_eps')), 'min(options_only_eps,conversion_eps)')
    assertions = []
    claims = list(plan.get('assertions', [])) if isinstance(plan.get('assertions'), list) else []
    if kind == 'eps_monthly' and 'corrected_weighted_shares' in metrics:
        claimed = re.search(r'(?:given|using)[^.!?\n]{0,100}weighted denominator(?: of| is|=)?\s*' + NUMBER_CAPTURE, question, re.I)
        if claimed:
            claims.append({'metric': 'corrected_weighted_shares', 'value': claimed['number'], 'quote': claimed.group()})
    for claim in claims:
        try:
            metric, quote = claim.get('metric'), claim.get('quote')
            if metric not in metrics or not isinstance(quote, str) or not quote or quote not in question:
                raise ValueError('An assertion must quote the actual QUESTION and name an executed metric')
            value = Decimal(str(claim['value']))
            if value not in set(numeric_reader(quote)):
                raise ValueError('Assertion number must appear in the quoted question')
            computed = Decimal(metrics[metric]['result'])
            assertions.append({'metric': metric, 'quote': quote, 'asserted': str(value), 'computed': str(computed),
                               'contradicted': abs(value - computed) > max(Decimal('1e-8'), abs(computed) * Decimal('1e-8'))})
        except (ValueError, TypeError, KeyError, ArithmeticError) as exception:
            errors.append('assertion: ' + str(exception))
    return {'tool': kind, 'metrics': metrics, 'unavailable': unavailable, 'bindings': bindings,
            'execution_steps': steps, 'assertions': assertions, 'errors': errors,
            'source_rule_normalizations': normalizations,
            'public_target_selection': target_selection(kind, source, question),
            'scope': 'Typed formulas executed; literal numeric/citation checks do not establish source-to-field semantic correctness.'}
