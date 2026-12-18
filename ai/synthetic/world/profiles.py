"""The ten companies of the synthetic world (DATA-02, plan 5.14), as data.

Every name here is invented: companies, banks, streets, registration and tax numbers. Banks come from
``BANKS``, which are invented too ("Bank Contoh Berhad" and others built on Malay words for "example",
"sample" and "test"). Supplier and customer names are built in ``books.py`` from the word pools below.
No profile holds an email address: contacts and sign-ins are slots (``co3-sup-012``), turned into
addresses only by ``people.address_for`` (5.14, the address plan).

A profile says what kind of suppliers and customers a company has and how they behave; ``books.py``
turns that into a month-by-month history from one seed. Tax rates are the ones the plan names (service tax
8% or 6%, sales tax 5% or 10%). They are what each fictional document prints; the application only ever
records printed tax and never computes it (ADR 0004).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal

D = Decimal


def derive_seed(seed: int, *parts) -> int:
    """A seed for one part of the world, stable across Python versions and processes (unlike ``hash``)."""
    text = ':'.join(str(part) for part in (seed, *parts))
    return int.from_bytes(hashlib.sha256(text.encode('utf-8')).digest()[:8], 'big')

# Invented banks. None of these is a real bank; the block-list test checks the real ones never appear.
BANKS = ('Bank Contoh Berhad', 'Bank Sampel Malaysia Berhad', 'Bank Teladan Berhad', 'Bank Rekaan Islam Berhad',
         'Perbankan Ujian Berhad')

# The printed tax codes a document can carry: (label, rate).
TAX_CODES: dict[str, tuple[str, Decimal]] = {
    'SV-8': ('Service tax 8%', D('0.08')),
    'SV-6': ('Service tax 6%', D('0.06')),
    'ST-10': ('Sales tax 10%', D('0.10')),
    'ST-5': ('Sales tax 5%', D('0.05')),
    'NT': ('No SST printed (not registered, exempt or not taxable)', D('0')),
}

# Word pools for invented supplier and customer names: uncommon Malaysian tree and plant names, paired at
# random so that each name is two of them plus a trade (``Jelutong Resak Hardware Supply``).
NAME_WORDS = ('Merbatu', 'Jelutong', 'Kelat', 'Medang', 'Nyatoh', 'Resak', 'Sepetir', 'Terentang', 'Mersawa',
              'Geronggang', 'Bebaru', 'Perupok', 'Simpoh', 'Tembusu', 'Mempening', 'Rambai', 'Kandis', 'Kuras',
              'Mempisang', 'Kundang', 'Bacang', 'Rumbia', 'Mengkuang', 'Kedondong', 'Gelam', 'Kelumpang', 'Senduduk',
              'Merpauh', 'Keledang', 'Penarahan', 'Bitis', 'Kasai', 'Sesendok', 'Ludai', 'Mata Ulat', 'Petai Belalang')
# Chinese-language suppliers (company 9): romanised and Chinese forms of words meaning "sample", "example",
# "test", "simulated", "model" and "virtual", so the name is plainly invented in both scripts.
CHINESE_WORDS = (('Yang Ben', '样本'), ('Shi Li', '示例'), ('Ce Shi', '测试'), ('Mo Ni', '模拟'), ('Fan Li', '范例'),
                 ('Xu Ni', '虚拟'))
STREET_WORDS = ('Contoh', 'Sampel', 'Teladan', 'Ujian', 'Rekaan')

# Invented people. Given names and family names are paired at random; no real person is meant.
GIVEN_NAMES = ('Aina', 'Farid', 'Hui Min', 'Kavitha', 'Rajesh', 'Siti Hajar', 'Wei Jie', 'Daniel', 'Nurul', 'Jason',
               'Priya', 'Haziq', 'Mei Ling', 'Arif', 'Shalini', 'Zulkifli', 'Grace', 'Iskandar', 'Li Ting', 'Vinod',
               'Amira', 'Kenneth', 'Sharmila', 'Hafiz', 'Joanne', 'Ravi', 'Syafiqah', 'Brandon', 'Yee Wen', 'Ezra')
FAMILY_NAMES = ('Abdullah', 'Tan', 'Ramasamy', 'Lim', 'Hassan', 'Wong', 'Nair', 'Lee', 'Ismail', 'Chong', 'Gill',
                'Ng', 'Yusof', 'Chin', 'Pillai', 'Teo', 'Rahman', 'Lau', 'Anak Jugah', 'Gimbang')

# Extra chart-of-accounts rows some companies need beyond the shared Malaysian SME chart
# (``company_pack.COA``): same columns.
RETENTION = ('1105', 'Retention Receivable', 'asset', 'asset', 'balance_sheet', 'Current assets', 'debit')
GATEWAY = ('1115', 'Payment Gateway Clearing', 'asset', 'asset', 'balance_sheet', 'Current assets', 'debit')
FEES = ('4030', 'Professional Fees Earned', 'income', 'revenue', 'profit_and_loss', 'Revenue', 'credit')
MEDICAL = ('4040', 'Medical Consultation and Treatment', 'income', 'revenue', 'profit_and_loss', 'Revenue', 'credit')
FREIGHT = ('4050', 'Freight and Delivery Income', 'income', 'revenue', 'profit_and_loss', 'Revenue', 'credit')
RAW = ('5060', 'Raw Materials Consumed', 'expense', 'cogs', 'profit_and_loss', 'Cost of sales', 'debit')
MEDICINE = ('5070', 'Medicines and Medical Supplies', 'expense', 'cogs', 'profit_and_loss', 'Cost of sales', 'debit')
FUEL = ('6175', 'Fuel and Tolls', 'expense', 'expense', 'profit_and_loss', 'Operating expenses', 'debit')
GATEWAY_FEES = ('6235', 'Payment Gateway Fees', 'expense', 'expense', 'profit_and_loss', 'Operating expenses', 'debit')

# How a customer pays. on_time: by the due date; late: 10 to 50 days after it; overdue: never inside the
# world, so it is still owed at the end (the reminder lane); partial: half, then the rest a month later;
# retention: 90%, the 10% retention stays receivable; grouped: several invoices in one transfer; cash: at the
# counter; gateway: through a payment gateway that pays out weekly, net of its fee.
PAYMENT_HABITS = ('on_time', 'late', 'overdue', 'partial', 'retention', 'grouped', 'cash', 'gateway')


@dataclass(frozen=True)
class SupplierKind:
    """A kind of supplier a company buys from, and how its documents behave.

    ``per_month`` is the expected number of documents per supplier per month; a fraction is a chance
    (0.5: about every other month). ``recurring`` bills keep one amount inside a narrow band, the
    ``bill.recurring`` case of 5.14. ``cash`` documents are receipts paid from petty cash.
    """
    key: str
    trade: str
    account: str
    low: Decimal
    high: Decimal
    tax_code: str
    terms: int
    items: tuple[str, ...]
    count: int = 1
    per_month: float = 1.0
    recurring: bool = False
    cash: bool = False
    language: str = 'en'  # en | ms | zh | mixed: the language the supplier's documents are printed in


@dataclass(frozen=True)
class CustomerKind:
    """A kind of customer a company sells to, and how it pays (one of ``PAYMENT_HABITS``)."""
    key: str
    trade: str
    account: str
    low: Decimal
    high: Decimal
    tax_code: str
    terms: int
    items: tuple[str, ...]
    count: int = 1
    per_month: float = 1.0
    habit: str = 'on_time'
    retainer: bool = False  # one fixed invoice on the first of every month


@dataclass(frozen=True)
class CompanyProfile:
    """One company of the world. ``code`` is its slot (``co3``); everything it owns is named after it."""
    number: int
    kind: str
    name: str
    trade: str
    exercises: str  # the "What it exercises" column of 5.14
    city: str
    state: str
    postcode: str
    bank: str
    statement_layout: str  # signed | debit_credit | dr_cr | no_reference (the four layouts of DATA-04)
    opening_bank: Decimal
    opening_cash: Decimal
    fixed_assets: tuple[tuple[str, Decimal], ...]
    share_capital: Decimal
    payroll: Decimal  # monthly salaries paid from the bank
    bank_fee: Decimal  # monthly bank charge
    suppliers: tuple[SupplierKind, ...]
    customers: tuple[CustomerKind, ...]
    extra_accounts: tuple[tuple[str, ...], ...] = ()
    accountants: int = 2
    seasonality: tuple[Decimal, ...] = (D('1'),) * 6
    # One headline per month, June to November 2026. A headline states only what that month's books hold, or
    # calendar context (a festival, a season), so labels written from the story (DATA-04) match the books.
    beats: tuple[str, ...] = ()
    features: frozenset[str] = frozenset()  # story features books.py acts on (see FEATURES)

    @property
    def code(self) -> str:
        return f'co{self.number}'

    @property
    def is_firm(self) -> bool:
        return 'firm' in self.features


# The story features ``books.py`` knows. A profile names the ones its row of 5.14 asks for; habits on the
# customer kinds (retention, partial, overdue, grouped, gateway) carry the rest.
FEATURES = frozenset({'cash_sales', 'cash_deposits', 'retainers', 'refunds', 'bank_change', 'chinese', 'firm',
                      'price_rise'})
STATEMENT_LAYOUTS = ('signed', 'debit_credit', 'dr_cr', 'no_reference')


def S(key, trade, account, low, high, tax, terms, items, **kw) -> SupplierKind:
    return SupplierKind(key, trade, account, D(low), D(high), tax, terms, tuple(items), **kw)


def C(key, trade, account, low, high, tax, terms, items, **kw) -> CustomerKind:
    return CustomerKind(key, trade, account, D(low), D(high), tax, terms, tuple(items), **kw)


def season(*values) -> tuple[Decimal, ...]:
    return tuple(D(v) for v in values)


# Suppliers most companies have in some form: premises, power, water and telephone.
def _rent(amount, account='6100'):
    return S('rent', 'Properties', account, amount, amount, 'SV-8', 7, ('Monthly rent of premises',), recurring=True)


def _power(low, high):
    return S('power', 'Power Services', '6110', low, high, 'SV-8', 14, ('Electricity charges for the month',),
             recurring=True)


def _telco(amount):
    return S('telco', 'Telecom Services', '6130', amount, amount, 'SV-8', 14, ('Business fibre and phone lines',),
             recurring=True)


def _water(low, high):
    return S('water', 'Water Services', '6120', low, high, 'NT', 14, ('Water charges for the month',),
             recurring=True)


PROFILES: tuple[CompanyProfile, ...] = (
    CompanyProfile(
        number=1, kind='cafe', name='Teduhan Senja Kopitiam Sdn. Bhd.', trade='café and kopitiam',
        exercises='Many small receipts; a bank statement with no reference column; service tax',
        city='Kuching', state='Sarawak', postcode='93250', bank=BANKS[0], statement_layout='no_reference',
        opening_bank=D('18000.00'), opening_cash=D('600.00'),
        fixed_assets=(('1330', D('24000.00')), ('1340', D('36000.00'))), share_capital=D('50000.00'),
        payroll=D('9800.00'), bank_fee=D('12.00'),
        suppliers=(
            S('produce', 'Fresh Produce', '5040', '90', '420', 'NT', 0,
              ('Sayur campur / Mixed vegetables', 'Telur ayam gred A (30 biji)', 'Ayam segar (kg)',
               'Santan segar (kg)', 'Daun pandan dan serai'), count=2, per_month=6, cash=True, language='mixed'),
            S('market', 'Market Stall', '5040', '15', '85', 'NT', 0,
              ('Limau kasturi', 'Cili padi (kg)', 'Bawang merah (kg)', 'Ikan bilis (kg)'), count=2, per_month=5,
              cash=True, language='ms'),
            S('coffee', 'Coffee Roasters', '5040', '480', '760', 'NT', 30,
              ('Kopi O beans 1 kg', 'Teh hitam 1 kg', 'Susu pekat (carton)')),
            S('packaging', 'Packaging Supplies', '5050', '180', '450', 'ST-10', 30,
              ('Paper cups 12 oz (1,000)', 'Takeaway boxes (500)', 'Straws and lids (carton)')),
            S('bakery', 'Home Bakery', '5040', '120', '300', 'NT', 14, ('Kuih muih tray', 'Roti kahwin (dozen)'),
              per_month=2),
            _rent('3200.00'), _power('640', '760'), _water('90', '130'), _telco('148.00'),
            S('pest', 'Pest Control', '6160', '180', '180', 'SV-8', 14, ('Monthly pest control service',),
              recurring=True),
        ),
        customers=(
            C('walkin', 'Walk-in Counter', '4020', '1800', '3200', 'SV-6', 0,
              ('Counter sales (daily summary)',), per_month=4, habit='cash'),
            C('office', 'Office Catering', '4020', '300', '1400', 'SV-6', 30,
              ('Coffee-break set', 'Packed lunch boxes', 'Hi-tea for meetings'), count=7, per_month=1.2),
            C('events', 'Events Catering', '4020', '1200', '3800', 'SV-6', 14,
              ('Buffet for 80 pax', 'Live laksa station', 'Kopi and teh tarik urns'), count=4, per_month=0.6),
        ),
        seasonality=season('1.00', '0.95', '1.15', '1.20', '0.90', '1.10'),
        beats=('School holidays; trade at its usual level',
               'A slightly quieter month',
               'Merdeka month lifts sales',
               'The busiest month, with Malaysia Day orders',
               'A quieter month; the electricity bill comes in about 30% higher',
               'Deepavali lifts sales again'),
        features=frozenset({'cash_sales', 'price_rise'}),
    ),
    CompanyProfile(
        number=2, kind='retail', name='Kedai Runcit Bebaru Perupok Sdn. Bhd.', trade='neighbourhood retail shop',
        exercises='Sales tax; frequent supplier bills; cash deposits',
        city='Sibu', state='Sarawak', postcode='96000', bank=BANKS[1], statement_layout='signed',
        opening_bank=D('22000.00'), opening_cash=D('1500.00'),
        fixed_assets=(('1330', D('18000.00')),), share_capital=D('40000.00'),
        payroll=D('7600.00'), bank_fee=D('15.00'),
        suppliers=(
            S('grocery', 'Grocery Wholesale', '5000', '600', '2400', 'ST-10', 30,
              ('Minyak masak 5 kg (carton)', 'Gula pasir 1 kg (bale)', 'Tepung gandum (bale)', 'Biskut (carton)'),
              count=3, per_month=3),
            S('drinks', 'Beverage Distributors', '5000', '500', '1600', 'ST-10', 30,
              ('Air mineral 1.5 L (carton)', 'Minuman berkarbonat (carton)', 'Kopi segera (carton)'), count=2,
              per_month=2),
            S('rice', 'Rice Trading', '5000', '800', '2000', 'NT', 14, ('Beras 10 kg (bag)',), per_month=2),
            S('household', 'Household Goods', '5000', '300', '900', 'ST-5', 30,
              ('Sabun basuh (carton)', 'Tisu tandas (bale)', 'Penyapu dan mop'), per_month=1.5),
            _rent('2800.00'), _power('820', '980'), _telco('128.00'),
            S('security', 'Security Services', '6280', '450', '450', 'SV-8', 14, ('CCTV monitoring',),
              recurring=True),
            S('transport', 'Lorry Transport', '5020', '120', '320', 'NT', 0, ('Delivery from wholesaler',),
              per_month=2, cash=True, language='ms'),
        ),
        customers=(
            C('walkin', 'Walk-in Counter', '4000', '2500', '4200', 'NT', 0, ('Counter sales (daily summary)',),
              per_month=6, habit='cash'),
            C('account', 'Account Customers', '4000', '200', '900', 'NT', 30,
              ('Monthly grocery account', 'Pantry supplies'), count=10, per_month=1),
            C('school', 'School Canteen', '4000', '600', '1500', 'NT', 30, ('Canteen supplies',), count=3,
              per_month=1, habit='late'),
        ),
        seasonality=season('1.00', '1.00', '1.05', '1.10', '0.95', '1.20'),
        beats=('Stock-take at the start of the half year',
               'An ordinary month of supplier bills',
               'Merdeka sales',
               'School term: account customers restock',
               'A quieter month; the director advances money to the bank',
               'Deepavali rush; the director advances money again'),
        features=frozenset({'cash_sales', 'cash_deposits'}),
    ),
    CompanyProfile(
        number=3, kind='construction', name='Binaan Kedondong Gelam Sdn. Bhd.', trade='building contractor',
        exercises='Large progress bills over the limit; retention; partial payments',
        city='Bintulu', state='Sarawak', postcode='97000', bank=BANKS[2], statement_layout='debit_credit',
        opening_bank=D('160000.00'), opening_cash=D('500.00'),
        fixed_assets=(('1300', D('180000.00')), ('1310', D('120000.00'))), share_capital=D('300000.00'),
        payroll=D('38000.00'), bank_fee=D('25.00'), accountants=3,
        extra_accounts=(RETENTION,),
        suppliers=(
            S('cement', 'Cement Distributors', '5000', '8000', '26000', 'ST-5', 30,
              ('Portland cement 50 kg (bag)', 'River sand (tonne)', 'Aggregate 20 mm (tonne)'), count=2,
              per_month=1.5),
            S('steel', 'Steel Trading', '5000', '12000', '42000', 'ST-10', 45,
              ('Steel bar Y12 (12 m)', 'Steel bar Y16 (12 m)', 'BRC mesh A10'), count=2, per_month=1),
            S('subcon', 'Engineering Works', '5030', '15000', '65000', 'SV-8', 30,
              ('Progress claim: electrical works', 'Progress claim: plumbing works', 'Piling works'), count=3,
              per_month=0.7),
            S('hire', 'Machinery Hire', '6150', '3500', '9000', 'SV-8', 30,
              ('Excavator hire (week)', 'Crane hire (day)', 'Scaffolding hire (month)'), count=2, per_month=1),
            S('fuel', 'Fuel Station', '6170', '80', '400', 'NT', 0, ('Diesel for site machinery',), per_month=4,
              cash=True),
            _rent('6500.00'), _power('1800', '2600'), _telco('260.00'),
        ),
        customers=(
            C('developer', 'Development', '4010', '80000', '240000', 'SV-8', 45,
              ('Progress claim no. {n}: main building works', 'Progress claim no. {n}: external works'),
              count=3, per_month=1, habit='retention'),
            C('owner', 'Holdings', '4010', '20000', '70000', 'SV-8', 30,
              ('Renovation works, stage {n}', 'Variation order {n}'), count=4, per_month=0.5, habit='partial'),
            C('facilities', 'Facilities Management', '4010', '8000', '25000', 'SV-8', 30,
              ('Repair works under term contract',), count=3, per_month=0.5),
        ),
        seasonality=season('0.90', '1.00', '1.10', '1.10', '1.00', '0.85'),
        beats=('Progress claims start the half year lower',
               'Claims at their usual level',
               'Claims rise; developers hold 10% retention as usual',
               'Claims stay high',
               'An ordinary month of claims',
               'Year-end: claims fall; some customers still pay in two parts'),
    ),
    CompanyProfile(
        number=4, kind='professional', name='Perunding Sepetir Merpauh PLT', trade='engineering and HR consultancy',
        exercises='Monthly retainers; overdue customers for the reminder lane',
        city='Kota Kinabalu', state='Sabah', postcode='88100', bank=BANKS[3], statement_layout='signed',
        opening_bank=D('45000.00'), opening_cash=D('300.00'),
        fixed_assets=(('1320', D('28000.00')),), share_capital=D('20000.00'),
        payroll=D('24000.00'), bank_fee=D('10.00'), extra_accounts=(FEES,),
        suppliers=(
            _rent('4200.00'), _power('380', '460'), _telco('210.00'),
            S('software', 'Cloud Software', '6260', '420', '420', 'SV-8', 14, ('Office software subscription',),
              recurring=True),
            S('insurance', 'Insurance Agency', '6220', '310', '310', 'NT', 30,
              ('Professional indemnity instalment',), recurring=True),
            S('printing', 'Printing Services', '6140', '150', '600', 'SV-8', 30,
              ('Report binding', 'Business cards', 'Printed proposals'), per_month=0.7),
            S('travel', 'Travel Agency', '6170', '400', '1800', 'SV-8', 14, ('Air tickets for site visit',),
              per_month=0.6),
            S('meals', 'Restaurant', '6210', '60', '420', 'SV-6', 0, ('Client lunch',), count=2, per_month=1,
              cash=True),
        ),
        customers=(
            C('retainer', 'Resorts', '4030', '3500', '3500', 'SV-8', 30, ('Monthly HR advisory retainer',),
              count=4, retainer=True),
            C('retainer_late', 'Agro Estates', '4030', '2800', '2800', 'SV-8', 30,
              ('Monthly engineering retainer',), count=3, retainer=True, habit='overdue'),
            C('project', 'Manufacturing', '4030', '6000', '22000', 'SV-8', 30,
              ('Feasibility study, phase {n}', 'Structural review', 'Staff handbook review'), count=6,
              per_month=0.4, habit='late'),
        ),
        seasonality=season('1.00', '1.00', '1.00', '1.00', '1.00', '1.00'),
        beats=('Retainers invoiced on the 1st',
               'An ordinary month',
               'Three retainer clients pay later than their terms',
               'Those three retainer clients stop paying',
               'Their invoices stay owing',
               'Year-end: the three clients still owe'),
        features=frozenset({'retainers'}),
    ),
    CompanyProfile(
        number=5, kind='clinic', name='Klinik Keluarga Tembusu Kasai Sdn. Bhd.', trade='family clinic',
        exercises='Regular monthly suppliers; items with special tax treatment',
        city='Sandakan', state='Sabah', postcode='90000', bank=BANKS[4], statement_layout='dr_cr',
        opening_bank=D('38000.00'), opening_cash=D('800.00'),
        fixed_assets=(('1300', D('65000.00')), ('1340', D('40000.00'))), share_capital=D('100000.00'),
        payroll=D('21000.00'), bank_fee=D('12.00'), extra_accounts=(MEDICAL, MEDICINE),
        suppliers=(
            S('pharma', 'Pharmaceutical Distributors', '5070', '2200', '5200', 'NT', 30,
              ('Paracetamol 500 mg (box of 100)', 'Amoxicillin 250 mg (box)', 'Antihistamine syrup (bottle)'),
              count=2, per_month=1, recurring=True),
            S('consumables', 'Medical Supplies', '5070', '600', '1500', 'ST-10', 30,
              ('Disposable syringes (box)', 'Examination gloves (box)', 'Face masks (box)'), per_month=1,
              recurring=True),
            S('lab', 'Diagnostic Laboratory', '5030', '1200', '2600', 'NT', 30, ('Outsourced blood tests',),
              per_month=1),
            S('waste', 'Clinical Waste Services', '6160', '280', '280', 'SV-8', 14,
              ('Clinical waste collection',), recurring=True),
            _rent('5200.00'), _power('520', '640'), _water('60', '90'), _telco('168.00'),
            S('cleaning', 'Cleaning Services', '6160', '650', '650', 'SV-8', 14, ('Daily cleaning contract',),
              recurring=True),
        ),
        customers=(
            C('patients', 'Patients Counter', '4040', '5500', '8500', 'NT', 0, ('Consultation and treatment',),
              per_month=4, habit='cash'),
            C('panel', 'Panel Insurance', '4040', '1800', '6500', 'NT', 30, ('Panel patients for the month',),
              count=4, per_month=1),
            C('corporate', 'Corporate Health', '4040', '900', '3000', 'NT', 45, ('Staff medical check-ups',),
              count=4, per_month=0.5, habit='late'),
            C('foreign', 'Expatriate Services', '4040', '400', '1200', 'SV-6', 14,
              ('Treatment for a non-Malaysian patient',), count=2, per_month=0.5),
        ),
        beats=('Patient fees and panel claims at their usual level',
               'Recurring medicine and service bills arrive',
               'Corporate clients pay after their terms, as every month',
               'An ordinary month',
               'Supplier prices hold inside their usual band',
               'Year-end: an ordinary month'),
        features=frozenset({'cash_sales'}),
    ),
    CompanyProfile(
        number=6, kind='logistics', name='Angkutan Kelumpang Penarahan Sdn. Bhd.', trade='trucking and logistics',
        exercises='Fuel and toll receipts; many-to-one payments',
        city='Miri', state='Sarawak', postcode='98000', bank=BANKS[0], statement_layout='debit_credit',
        opening_bank=D('70000.00'), opening_cash=D('1200.00'),
        fixed_assets=(('1310', D('420000.00')),), share_capital=D('250000.00'),
        payroll=D('32000.00'), bank_fee=D('20.00'), accountants=3, extra_accounts=(FREIGHT, FUEL),
        suppliers=(
            S('fuel', 'Fuel Station', '6175', '120', '480', 'NT', 0, ('Diesel (litres)',), count=3, per_month=5,
              cash=True),
            S('toll', 'Highway Toll Plaza', '6175', '8', '60', 'NT', 0, ('Toll charge',), count=2, per_month=6,
              cash=True, language='ms'),
            S('tyres', 'Tyre Services', '6150', '1200', '4800', 'SV-8', 30,
              ('Tyre replacement 11R22.5 (pc)', 'Wheel alignment'), per_month=1),
            S('workshop', 'Lorry Workshop', '6150', '800', '5500', 'SV-8', 30,
              ('Engine service', 'Brake overhaul', 'Gearbox repair'), count=2, per_month=1),
            S('insurance', 'Insurance Agency', '6220', '2400', '2400', 'NT', 30, ('Fleet insurance instalment',),
              recurring=True),
            _rent('5800.00'), _power('700', '900'), _telco('240.00'),
        ),
        customers=(
            C('shipper', 'Timber Export', '4050', '3000', '12000', 'SV-6', 30,
              ('Haulage Miri to Bintulu, trip {n}', 'Container haulage, trip {n}'), count=5, per_month=2.5,
              habit='grouped'),
            C('distribution', 'Distribution', '4050', '800', '3500', 'SV-6', 30,
              ('Local delivery runs for the week',), count=5, per_month=2),
            C('oneoff', 'Machinery Movers', '4050', '1500', '6000', 'SV-6', 14, ('Low-loader hire',), count=3,
              per_month=0.4),
        ),
        beats=('Fuel and toll receipts at their usual level',
               'Shippers pay a month of trips in one transfer',
               'Shippers again pay in grouped transfers',
               'Tyre and workshop bills as usual',
               'The electricity bill comes in about 30% higher',
               'Year-end: grouped payments continue'),
        features=frozenset({'price_rise'}),
    ),
    CompanyProfile(
        number=7, kind='ecommerce', name='Simpoh Kundang Online Sdn. Bhd.', trade='online home-goods seller',
        exercises='Payment-gateway payouts; bank charges; refunds as credit notes',
        city='Kuching', state='Sarawak', postcode='93350', bank=BANKS[1], statement_layout='signed',
        opening_bank=D('30000.00'), opening_cash=D('200.00'),
        fixed_assets=(('1320', D('15000.00')),), share_capital=D('60000.00'),
        payroll=D('11000.00'), bank_fee=D('18.00'), extra_accounts=(GATEWAY, GATEWAY_FEES),
        suppliers=(
            S('goods', 'Home Goods Trading', '5000', '3000', '9000', 'ST-10', 30,
              ('Cushion covers (pack of 20)', 'Ceramic mugs (carton)', 'Storage boxes (carton)'), count=3,
              per_month=1),
            S('courier', 'Courier Services', '5020', '900', '2600', 'SV-6', 14, ('Parcel delivery charges',),
              per_month=1),
            S('packaging', 'Packaging Supplies', '5050', '300', '900', 'ST-10', 30,
              ('Bubble wrap rolls', 'Shipping boxes (bundle)'), per_month=1),
            S('ads', 'Digital Marketing', '6200', '800', '2500', 'SV-8', 14, ('Online advertising campaign',),
              per_month=1),
            _rent('2200.00'), _telco('148.00'),
        ),
        customers=(
            C('marketplace', 'Online Shoppers', '4000', '4000', '9000', 'NT', 0,
              ('Marketplace orders for the week',), per_month=4, habit='gateway'),
            C('b2b', 'Office Interiors', '4000', '1500', '5000', 'NT', 30, ('Bulk order of home goods',), count=4,
              per_month=0.6),
        ),
        seasonality=season('1.40', '0.90', '1.00', '0.95', '1.00', '1.50'),
        beats=('The mid-year sale lifts orders',
               'A quieter month; refunds come back as credit notes',
               'Weekly payouts arrive net of the gateway fee',
               'A slightly quieter month',
               'An ordinary month of payouts and refunds',
               'Year-end sale week; the director advances money to the bank'),
        features=frozenset({'refunds'}),
    ),
    CompanyProfile(
        number=8, kind='manufacturer', name='Kilang Keledang Bitis Sdn. Bhd.', trade='furniture manufacturer',
        exercises='Raw-material suppliers; a supplier whose bank details change',
        city='Kota Samarahan', state='Sarawak', postcode='94300', bank=BANKS[2], statement_layout='dr_cr',
        opening_bank=D('95000.00'), opening_cash=D('600.00'),
        fixed_assets=(('1300', D('260000.00')),), share_capital=D('200000.00'),
        payroll=D('42000.00'), bank_fee=D('22.00'), extra_accounts=(RAW,),
        suppliers=(
            S('timber', 'Timber Trading', '5060', '9000', '28000', 'NT', 45,
              ('Sawn timber, meranti (tonne)', 'Plywood 18 mm (sheet)', 'Rubberwood boards (m3)'), count=3,
              per_month=1),
            S('hardware', 'Hardware Supply', '5060', '1200', '4500', 'ST-10', 30,
              ('Hinges and drawer runners (box)', 'Screws and dowels (carton)', 'Wood glue 20 kg'), count=2,
              per_month=1),
            S('finishing', 'Paint and Lacquer', '5060', '1500', '5000', 'ST-10', 30,
              ('Nitrocellulose lacquer 18 L', 'Wood stain 5 L', 'Sanding discs (box)'), per_month=1),
            S('freight', 'Freight Forwarding', '5020', '1200', '3800', 'SV-6', 30, ('Container freight to port',),
              per_month=1),
            _rent('7500.00'), _power('4200', '5600'), _water('300', '420'), _telco('260.00'),
        ),
        customers=(
            C('dealer', 'Furniture Gallery', '4000', '12000', '45000', 'ST-10', 45,
              ('Dining sets (set)', 'Wardrobes (unit)', 'Office desks (unit)'), count=6, per_month=0.8),
            C('hotel', 'Hotel Projects', '4000', '30000', '90000', 'ST-10', 60, ('Room furniture package',),
              count=2, per_month=0.3, habit='late'),
            C('export', 'Export Buyers', '4000', '20000', '60000', 'NT', 30, ('Export order, FOB Kuching',),
              count=2, per_month=0.3),
        ),
        beats=('Timber, hardware and lacquer bills as usual',
               'An ordinary month',
               'Shipments to dealers on schedule',
               'A timber supplier sends a bill with new bank details',
               'An ordinary month',
               'Year-end shipments to dealers'),
        features=frozenset({'bank_change'}),
    ),
    CompanyProfile(
        number=9, kind='trading', name='Perdagangan Mempening Sesendok Sdn. Bhd.',
        trade='general trading with Chinese-language suppliers',
        exercises='Chinese and mixed-language documents',
        city='Sibu', state='Sarawak', postcode='96000', bank=BANKS[3], statement_layout='debit_credit',
        opening_bank=D('52000.00'), opening_cash=D('700.00'),
        fixed_assets=(('1310', D('85000.00')),), share_capital=D('120000.00'),
        payroll=D('16500.00'), bank_fee=D('15.00'), accountants=3,
        suppliers=(
            S('zh_hardware', '五金贸易 Hardware Trading', '5000', '2500', '9000', 'ST-10', 30,
              ('五金工具 Hand tools (box)', '电线 Electrical wire (roll)', '螺丝 Screws (carton)'), count=2,
              per_month=1, language='zh'),
            S('zh_food', '食品贸易 Food Trading', '5000', '1800', '6500', 'NT', 30,
              ('干货 Dried goods (carton)', '酱油 Soy sauce (carton)', '米粉 Rice vermicelli (bale)'), count=2,
              per_month=1, language='zh'),
            S('zh_packaging', '包装 Packaging', '5050', '600', '2000', 'ST-10', 30,
              ('纸箱 Cartons (bundle)', '胶带 Packing tape (box)'), per_month=1, language='zh'),
            S('local', 'Trading', '5000', '1500', '5000', 'ST-10', 30, ('Mixed household goods (carton)',),
              count=2, per_month=1, language='mixed'),
            _rent('3600.00'), _power('520', '700'), _telco('168.00'),
        ),
        customers=(
            C('shops', 'Sundry Shop', '4000', '2500', '8000', 'NT', 30,
              ('Mixed goods order', 'Dried goods restock'), count=8, per_month=1, habit='late'),
            C('restaurants', 'Restaurant', '4000', '1500', '4000', 'NT', 14, ('Kitchen supplies',), count=4,
              per_month=1),
        ),
        beats=('Bills arrive in Chinese from five suppliers',
               'Mixed-language bills from two suppliers',
               'The director advances money to the bank',
               'Mid-autumn festival month',
               'The electricity bill comes in about 30% higher',
               'Year-end: an ordinary month'),
        features=frozenset({'chinese', 'price_rise'}),
    ),
    CompanyProfile(
        number=10, kind='firm', name='Akauntan Rumbia Kandis PLT', trade='accounting firm',
        exercises='Its own books, plus staff who each hold an accountant login in several of companies 1 to 9',
        city='Kuching', state='Sarawak', postcode='93100', bank=BANKS[4], statement_layout='signed',
        opening_bank=D('60000.00'), opening_cash=D('300.00'),
        fixed_assets=(('1320', D('35000.00')),), share_capital=D('30000.00'),
        payroll=D('28000.00'), bank_fee=D('10.00'), accountants=3, extra_accounts=(FEES,),
        suppliers=(
            _rent('5400.00'), _power('520', '640'), _telco('260.00'),
            S('software', 'Accounting Software', '6260', '980', '980', 'SV-8', 14,
              ('Practice software subscription',), recurring=True),
            S('insurance', 'Insurance Agency', '6220', '420', '420', 'NT', 30,
              ('Professional indemnity instalment',), recurring=True),
            S('printing', 'Printing Services', '6140', '200', '700', 'SV-8', 30,
              ('Financial statements binding', 'Letterheads'), per_month=0.8),
            S('courier', 'Courier Services', '6280', '40', '180', 'SV-6', 0, ('Documents to clients',),
              per_month=2, cash=True),
        ),
        customers=(
            C('bookkeeping', 'Ventures', '4030', '2500', '4800', 'SV-8', 30, ('Monthly bookkeeping retainer',),
              count=9, retainer=True),
            C('tax', 'Holdings', '4030', '1800', '6000', 'SV-8', 30,
              ('Tax computation and filing', 'Annual return'), count=4, per_month=0.4, habit='late'),
        ),
        beats=('Half-year close for nine retainer clients',
               'Audit fieldwork season',
               'Tax-work clients pay after their terms',
               'An ordinary month',
               'Retainers invoiced on the 1st as usual',
               'Year-end planning with clients'),
        features=frozenset({'firm', 'retainers'}),
    ),
)

PROFILE_BY_CODE: dict[str, CompanyProfile] = {profile.code: profile for profile in PROFILES}
WORLD_CODES: tuple[str, ...] = tuple(PROFILE_BY_CODE)
FIRM_CODE = 'co10'

# The three sizes of 5.14: which companies, how many months. Every size starts in June 2026 and is a prefix
# of ``full`` for the companies it has, so a company's months in ``demo`` equal its first month in ``uat``
# and ``full`` from the same seed.
SIZES: dict[str, tuple[tuple[str, ...], int]] = {
    'demo': (('co1', 'co3', 'co10'), 1),
    'uat': (('co1', 'co2', 'co3', 'co4', 'co5', 'co10'), 3),
    'full': (WORLD_CODES, 6),
}
START_YEAR, START_MONTH = 2026, 6
MONTH_COUNT = 6
DEFAULT_SEED = 2026_12_18
