"""Versioned M2 -> existing accounting storage/API boundary. No approval or DB I/O."""
from copy import deepcopy
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation, localcontext
import re
from uuid import UUID
from services.extraction.contracts.field_catalog import CANONICAL_FIELD_TYPES, CANONICAL_DOCUMENT_FIELDS

VERSION = 'accounting-fields/1.3'
FIELD_KEYS = {

    **{key: key for key in CANONICAL_FIELD_TYPES},
    'supplier_name': 'supplier', 'provider_name': 'supplier', 'merchant_name': 'supplier',
    'vendor_name': 'supplier', 'seller': 'supplier', 'merchant': 'supplier',
    'invoice_number': 'invoice', 'invoice_date': 'date', 'due_date': 'due',
    'tax_amount': 'tax', 'total_amount': 'total', 'buyer_name': 'customer',
    'customer_name': 'customer', 'buyer': 'customer',
    'reference_number': 'reference',
    # Legacy structured-note imports stored classification alongside fields.
    # It is a type alias, not an invoice number or accounting amount.
    'document_kind': 'type',
    'receipt': 'reference',
    'issuer': 'supplier', 'bill_date': 'date',
    'transaction_date': 'date',
    'account_number': 'account_number', 'billing_period': 'billing_period',
    'transaction_time': 'transaction_time', 'payment_method': 'payment_method',
    'credit_note_number': 'reference', 'debit_note_number': 'reference',
    'original_invoice_number': 'invoice', 'related_invoice_number': 'invoice',
    'document_allowances': 'allowances', 'allowance_total': 'allowances',
    'document_charges': 'charges', 'charge_total': 'charges',
    'prepaid_amount': 'prepaid', 'rounding_amount': 'rounding',
    'total_excluding_tax': 'total_excluding_tax', 'total_including_tax': 'total_including_tax',
    'amount_due': 'amount_due',
    **{key: key for key in ('supplier', 'invoice', 'date', 'due', 'currency', 'subtotal',
                           'tax', 'discount', 'total', 'customer', 'reference', 'type',
                           'allowances', 'charges', 'prepaid', 'rounding', 'total_excluding_tax',
                           'total_including_tax', 'amount_due', 'payment_terms', 'received_date',
                           'expense_category', 'payment_reference', 'tendered_amount', 'change_given',
                           'amount_paid', 'outstanding_amount', 'purchase_order_number',
                           'goods_receipt_reference', 'refund_indicator',
                           'supplier_address', 'customer_address', 'supplier_tax_id', 'customer_tax_id')},
}
MONEY = {'subtotal', 'tax', 'discount', 'total', 'allowances', 'charges', 'prepaid', 'rounding',
         'total_excluding_tax', 'total_including_tax', 'amount_due', 'tendered_amount',
         'change_given', 'amount_paid', 'outstanding_amount'}
# ISO 4217 major currencies used by the accounting workspace. The allowlist
# prevents arbitrary three-letter strings; minor units are used by validation.
CURRENCY_MINOR_UNITS = {
    'BHD': 3, 'CLP': 0, 'DJF': 0, 'GNF': 0, 'ISK': 0, 'JPY': 0, 'KMF': 0,
    'KRW': 0, 'PYG': 0, 'RWF': 0, 'UGX': 0, 'UYI': 0, 'VND': 0, 'VUV': 0,
    'XAF': 0, 'XOF': 0, 'XPF': 0,
    'AED': 2, 'AUD': 2, 'CAD': 2, 'CHF': 2, 'CNY': 2, 'DKK': 2, 'EUR': 2,
    'GBP': 2, 'HKD': 2, 'IDR': 2, 'INR': 2, 'MYR': 2, 'NOK': 2, 'NZD': 2,
    'PHP': 2, 'PKR': 2, 'PLN': 2, 'RUB': 2, 'SAR': 2, 'SEK': 2, 'SGD': 2,
    'THB': 2, 'TRY': 2, 'TWD': 2, 'USD': 2, 'ZAR': 2,
}
# Every header amount a person can correct: MONEY, and the amounts only a bill prints.
HEADER_MONEY = MONEY | {'payment_amount', 'previous_balance', 'arrears', 'adjustment_total', 'credit_total', 'late_fee'}
STATES = {'resolved', 'missing', 'ambiguous', 'conflict', 'unsupported', 'unreadable'}
RESOLUTIONS = {'parser_preserved', 'candidate_for_review', 'unresolved_missing'}


def decimal_text(value, precision=14, scale=2):
    """Reject floats, malformed grouping, non-finite values and lossy NUMERIC writes."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError('Financial values must be decimal strings or Decimal values.')
    text = str(value)
    if not re.fullmatch(r'-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?', text):
        raise ValueError('Malformed decimal value.')
    try:
        number = Decimal(text.replace(',', ''))
        with localcontext() as context:
            context.prec = max(50, len(text) + scale)
            if (not number.is_finite() or abs(number) >= Decimal(10) ** (precision - scale)
                    or number.quantize(Decimal(10) ** -scale) != number):
                raise ValueError('Value cannot be stored exactly in the existing NUMERIC column.')
    except InvalidOperation as exc:
        raise ValueError('Malformed decimal value.') from exc
    return format(number, 'f')


def money_problem(value, currency=None):
    """What a person must change in a header amount, or None when the books can hold it exactly.

    The rule is ``decimal_text``, with no more decimals than the currency has. The column holds two, so a
    currency with three is held to two. Nothing is rounded.
    """
    scale = min(2, CURRENCY_MINOR_UNITS.get(currency, 2))
    try:
        decimal_text(value, 12 + scale, scale)
        return None
    except ValueError:
        try:
            number = Decimal(str(value).replace(',', ''))
        except InvalidOperation:
            number = None
    if number is None or not number.is_finite():
        return 'Enter the amount in digits with a dot, for example 1250.00.'
    if abs(number) >= Decimal(10) ** 12:
        return 'This amount is too large to store. Check it against the document.'
    if currency not in CURRENCY_MINOR_UNITS:
        return 'Use at most two decimals.'
    name = 'RM' if currency == 'MYR' else currency
    return f'Use at most two decimals for {name}.' if scale else f'Use a whole amount for {name}, without decimals.'


def stored_currency(rows):
    """The document's currency among its stored fields, or None when it is missing or not usable."""
    row = next((row for row in rows if row['field_key'] == 'currency'), None)
    try:
        return effective_value(row) if row else None
    except ValueError:
        return None


def field_value(key, value):
    if value is None:
        return None
    value_type = CANONICAL_FIELD_TYPES.get(key)
    if value_type == 'boolean':
        if value is True or isinstance(value, str) and value.strip().casefold() == 'true':
            return True
        if value is False or isinstance(value, str) and value.strip().casefold() == 'false':
            return False
        raise ValueError('Boolean fields require true or false.')
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise ValueError('Extracted fields require nonempty strings or null.')
    if key in MONEY:
        return decimal_text(value)
    if key in {'date', 'due'} or value_type == 'date':
        if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
            raise ValueError('Dates require YYYY-MM-DD.')
        date.fromisoformat(value)
    if value_type == 'decimal':
        if not re.fullmatch(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?', value):
            raise ValueError('Decimal fields require a plain finite decimal string.')
        if not Decimal(value).is_finite():
            raise ValueError('Decimal fields must be finite.')
    if (key == 'currency' or value_type == 'currency') and value not in CURRENCY_MINOR_UNITS:
        raise ValueError('Currency must be an assigned supported ISO 4217 code.')
    if key == 'transaction_time' or value_type == 'time':
        if not re.fullmatch(r'[0-9]{2}:[0-9]{2}(?::[0-9]{2})?', value):
            raise ValueError('Transaction time requires HH:MM or HH:MM:SS.')
        time.fromisoformat(value)
    return value


def _cell(cell, key, *, numeric=None):
    if not isinstance(cell, dict) or cell.get('state') not in STATES:
        raise ValueError('Malformed extraction cell/state.')
    state, value = cell['state'], cell.get('value')
    if value is not None and not isinstance(value, str):
        raise ValueError('M2 cell values must be strings or null.')
    if state != 'resolved' and value is not None:
        raise ValueError('Unresolved parser fields must retain null values.')
    if state == 'resolved' and value is None:
        raise ValueError('Resolved parser fields require a value.')
    normalized = decimal_text(value, *numeric) if numeric else field_value(key, value)
    stored_value = str(normalized).lower() if isinstance(normalized, bool) else normalized
    raw = cell.get('raw_text')
    evidence, candidates = deepcopy(cell.get('evidence', [])), deepcopy(cell.get('candidates', []))
    if (raw is not None and not isinstance(raw, str)) or not isinstance(evidence, list) or not isinstance(candidates, list):
        raise ValueError('Malformed raw text, evidence or candidates.')
    if any(not isinstance(item, dict) or item.get('auto_accepted') is True for item in candidates):
        raise ValueError('Candidates must remain unaccepted objects.')
    candidate = cell.get('ai_candidate')
    if candidate is not None:
        if not isinstance(candidate, str) or not candidate.strip():
            raise ValueError('AI candidates require nonempty strings or null.')
        details = cell.get('ai_candidate_details')
        candidates.append({'source': 'ai', 'value': candidate, 'auto_accepted': False,
                           **(details if isinstance(details, dict) else {})})
    resolution = cell.get('resolution')
    if resolution in {'parser_resolved', 'parser_preserved'}:
        resolution = 'parser_preserved'
    elif resolution in {None, 'unresolved', 'unresolved_missing'}:
        resolution = 'parser_preserved' if state == 'resolved' else 'unresolved_missing'
    elif resolution not in RESOLUTIONS:
        raise ValueError('Unsupported extraction resolution.')
    methods = {'parser_mapping': 'PARSER', 'PARSER': 'PARSER', 'OCR': 'OCR', 'VLM': 'VLM'}
    if cell.get('method') not in methods:
        raise ValueError('Unsupported extraction method.')
    if methods[cell['method']] == 'VLM':
        resolution = 'candidate_for_review'
        if value is not None:
            candidates.append({'source': 'ai', 'value': value, 'auto_accepted': False})
    confidence = cell.get('confidence')
    if confidence is not None:
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float, Decimal)):
            raise ValueError('Malformed confidence.')
        score = Decimal(str(confidence))
        if not score.is_finite() or not 0 <= score <= 1:
            raise ValueError('Confidence must be null or between zero and one.')
    return {
        'field_key': key, 'field_label': key.replace('_', ' ').title(), 'extraction_state': state,
        'resolution': resolution, 'raw_value': raw, 'normalized_value': stored_value,
        'current_value': stored_value if state == 'resolved' and resolution != 'candidate_for_review' else None,
        'confidence': confidence, 'evidence': evidence, 'candidates': candidates,
        'extraction_method': methods[cell['method']], 'model_name': cell.get('model_name'),
        'model_version': cell.get('model_version'), 'schema_version': VERSION,
    }


def map_m2_result(result, document_id):
    if (not isinstance(result, dict) or result.get('schema_version') != '0.1.0-proposed'
            or result.get('mode') != 'module2_public_result' or result.get('document_id') != document_id):
        raise ValueError('Unsupported M2 contract or document identity.')
    safety = result.get('safety')
    if (not isinstance(safety, dict) or result.get('review_required') is not True
            or result.get('accounting_approval_performed') is not False
            or safety.get('ai_candidate_auto_accepted') is not False
            or safety.get('automatic_accounting_approval') is not False):
        raise ValueError('M2 must require review and must never approve candidates.')
    if (not isinstance(result.get('document_type'), dict) or not isinstance(result.get('provenance'), dict)
            or result.get('status') not in {'parser_only_needs_review', 'human_review_required',
                'ai_attempt_failed_needs_review', 'candidate_for_review', 'unresolved_needs_review', 'parser_preserved'}):
        raise ValueError('Malformed M2 classification, provenance or review status.')
    if not isinstance(result.get('fields'), dict) or not isinstance(result.get('line_items'), list):
        raise ValueError('Malformed M2 fields/lines.')
    fields = {}
    source_kind = (result.get('document_type') or {}).get('value')
    for source_key, cell in result['fields'].items():
        # Bills use payment_amount; receipts retain amount_paid.
        mapped_source_key = (
            'payment_amount'
            if source_kind == 'bill' and source_key == 'amount_paid'
            else source_key
        )

        if mapped_source_key not in FIELD_KEYS:
            raise ValueError('Unsupported extracted field: ' + source_key)

        # The canonical vocabulary only defines invoice, bill and receipt. Other kinds
        # keep their evidence and reach review as EX-002 instead of failing the job.
        if (source_kind in {'invoice', 'bill', 'receipt'}
                and mapped_source_key in CANONICAL_FIELD_TYPES
                and mapped_source_key != 'tax_amount'
                and source_kind not in CANONICAL_DOCUMENT_FIELDS[mapped_source_key]):
            raise ValueError(
                'Field is outside the canonical document scope: ' + source_key
            )

        key = FIELD_KEYS[mapped_source_key]
        stored = _cell(cell, key)
        if key in fields:
            # Several source names share one stored key on credit and debit notes. An empty
            # one says nothing, so it must not fail the job; two real values still conflict.
            has_content = lambda row: row['normalized_value'] is not None or bool(row['candidates']) or bool(row['evidence'])
            if has_content(fields[key]) and has_content(stored):
                raise ValueError('Conflicting aliases for field: ' + key)
            if has_content(fields[key]):
                continue
        fields[key] = stored
    lines = []
    names = {'description': 'description', 'quantity': 'quantity', 'unit_price': 'unit_price', 'line_total': 'amount'}
    for number, row in enumerate(result['line_items'], 1):
        if not isinstance(row, dict) or set(row) != set(names):
            raise ValueError('Unsupported line-item shape.')
        cells = {target: _cell(row[source], target, numeric={'quantity': (14, 3), 'unit_price': (14, 4),
                                                           'amount': (14, 2)}.get(target))
                 for source, target in names.items()}
        lines.append({
            'line_number': number, **{name: cell['current_value'] for name, cell in cells.items()},
            'field_states': {name: cell['extraction_state'] for name, cell in cells.items()},
            'evidence': {name: cell['evidence'] for name, cell in cells.items()},
            'candidates': {name: cell['candidates'] for name, cell in cells.items()},
        })
    return {'version': VERSION, 'fields': list(fields.values()), 'line_items': lines,
            'document_kind': deepcopy(result.get('document_type')),
            'category': result.get('category'), 'review_required': True}


def effective_value(row):
    """Human current values win; unresolved/candidate values never use raw fallback."""
    key = FIELD_KEYS.get(row['field_key'])
    if key is None:
        raise ValueError('Unsupported stored field: '+row['field_key'])
    corrected = row.get('corrected_at') is not None and row.get('corrected_by') is not None
    if not corrected and (row.get('extraction_state') != 'resolved' or row.get('resolution') == 'candidate_for_review'):
        return None
    value = row.get('current_value')
    if value is None and not corrected:
        value = row.get('normalized_value')
    # Raw text is evidence, not a normalized/verified accounting value.
    return field_value(key, value)


def record_values(rows):
    values = {}
    for row in rows:
        key = FIELD_KEYS.get(row['field_key'])
        if key in values:
            raise ValueError('Conflicting stored aliases for field: '+str(key))
        values[key] = effective_value(row)
    return values


def readable_value(row, currency=None):
    """(value, what to correct). A stored value that breaks the rules reads as None with the reason, so the review
    page opens and a person can repair it. Every other reader stays strict: ``effective_value`` raises."""
    key = FIELD_KEYS.get(row['field_key'], row['field_key'])
    try:
        value = effective_value(row)
    except ValueError as exc:
        if row['field_key'] not in FIELD_KEYS:
            raise  # not a field the product knows: there is nothing a person could correct
        return None, (key in HEADER_MONEY and money_problem(row.get('current_value'), currency)) or str(exc)
    return value, money_problem(value, currency) if key in HEADER_MONEY and value is not None else None


def prediction_dto(row, currency=None):
    from services.extraction.contracts.reliability import field_guidance, review_signal
    value, problem = readable_value(row, currency)
    guidance = field_guidance(row)
    if problem:
        guidance['warnings'] = [{'code': 'NEEDS_CORRECTION', 'message': problem, 'reviewed': False}, *guidance['warnings']]
    return {
        # Document-level issues (date order assumed) are not on the row yet; a filled
        # field without source evidence, such as a configured default, already shows 'check'.
        'reviewSignal': 'check' if problem else review_signal(evidence=row.get('evidence') or [], candidates=row.get('candidates') or [],
                                      resolution=row.get('resolution'), extraction_state=row.get('extraction_state')),
        'key': row['field_key'], 'label': row['field_label'], 'value': value,
        'needsCorrection': problem,
        'rawValue': row.get('raw_value'), 'normalizedValue': row.get('normalized_value'),
        'currentValue': row.get('current_value'),
        'confidence': float(row['confidence']) if row.get('confidence') is not None else None,
        'state': row.get('extraction_state'), 'resolution': row.get('resolution'),
        'evidence': row.get('evidence', []), 'candidates': row.get('candidates', []),
        'method': row.get('extraction_method'), 'modelName': row.get('model_name'),
        'modelVersion': row.get('model_version'), 'schemaVersion': row.get('schema_version'),
        'correctedBy': str(row['corrected_by']) if row.get('corrected_by') is not None else None,
        'correctedAt': str(row['corrected_at']) if row.get('corrected_at') is not None else None,
        **guidance,
    }


def line_dto(row, *, corrections=()):
    from services.extraction.contracts.reliability import field_guidance
    reviewed = {key: next((item for item in corrections if str(item['line_item_id']) == str(row['id'])
                          and item['field_key'] == key), {})
                for key in ('description', 'quantity', 'unit_price', 'amount')}
    return {'id': str(row['id']), 'description': row.get('description'),
            'quantity': decimal_text(row.get('quantity'), 14, 3),
            'unit_price': decimal_text(row.get('unit_price'), 14, 4),
            'amount': decimal_text(row.get('amount')),
            'fieldStates': row.get('field_states', {}), 'evidence': row.get('evidence', {}),
            'candidates': row.get('candidates', {}),
            'methods': {key: ('OCR' if any(e.get('from_ocr') for e in evidence) else 'PARSER') if evidence else None
                        for key, evidence in (row.get('evidence') or {}).items()},
            'guidance': {key: field_guidance({
                'field_key': key, 'extraction_state': (row.get('field_states') or {}).get(key),
                'evidence': (row.get('evidence') or {}).get(key, []),
                'candidates': (row.get('candidates') or {}).get(key, []),
                'corrected_by': reviewed[key].get('corrected_by'),
                'corrected_at': reviewed[key].get('corrected_at'),
            }) for key in ('description', 'quantity', 'unit_price', 'amount')}}


def json_safe(value):
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    return value


def approved_snapshot(document, extraction, fields, items, classification=None):
    """Build a new snapshot only; callers must enforce actual approval gates.

    ``classification`` is a person's type choice for this extraction (kind_choice); when
    given it is what the type gate checks. The extraction itself is copied unchanged.
    """
    if document.get('kind') not in {'invoice', 'bill', 'receipt', 'credit_note', 'debit_note'}:
        raise ValueError('Document kind must be explicitly confirmed.')
    if document.get('category') not in {'accounts_payable', 'accounts_receivable'}:
        raise ValueError('Business direction must be explicitly confirmed.')
    raw = extraction.get('raw_json') or {}
    if raw.get('mode') == 'module2_public_result':
        classification = classification or raw.get('document_type') or {}
        if classification.get('status') != 'classified' or classification.get('value') != document['kind']:
            raise ValueError('Unknown or conflicting document classification requires review.')
    values = record_values(fields)
    lines = [line_dto(row) for row in items]
    # Bills and receipts often print only an item total, so quantity and price stay empty there and are never invented.
    itemized_kinds = {'bill', 'receipt'}
    required_cells = ('description', 'amount') if document['kind'] in itemized_kinds else ('description', 'quantity', 'unit_price', 'amount')
    # Zero lines is right only when the source prints no item rows. Visible rows that were not read still block.
    no_rows_printed = document['kind'] in itemized_kinds and (raw.get('item_structure') or {}).get('status') == 'not_itemized'
    if (not lines and not no_rows_printed) or any(row[name] is None for row in lines for name in required_cells):
        raise ValueError('Line items must be resolved or corrected before standardisation.')
    return json_safe({'schemaVersion': VERSION, 'contentRevision': document['content_revision'],
                      'documentKind': document['kind'], 'category': document['category'],
                      'extraction': deepcopy(raw), 'reviewedFields': values,
                      'fieldPredictions': [prediction_dto(row) for row in fields], 'lineItems': lines})
