from decimal import Decimal
from datetime import timedelta


# Legacy UGX prices retained from the existing service. Replace only after Juba prices are approved.
PICKUP_AMOUNTS = {
    'Residential': Decimal('13000.00'),
    'Commercial': Decimal('15000.00'),
    'Industry': Decimal('20000.00'),
    'Construction & Demolition': Decimal('25000.00'),
    'Healthcare': Decimal('30000.00'),
    'Agriculture': Decimal('12000.00'),
}
SUBSCRIPTION_AMOUNTS = {
    'Weekly': Decimal('10000.00'),
    'Monthly': Decimal('38000.00'),
}


def pickup_amount_for_sector(sector):
    return PICKUP_AMOUNTS.get(sector, Decimal('10000.00'))


def subscription_amount_for_type(subscription_type):
    return SUBSCRIPTION_AMOUNTS.get(subscription_type)


def subscription_end_date_for_type(subscription_type, start_date):
    if subscription_type == 'Weekly':
        return start_date + timedelta(weeks=1)
    if subscription_type == 'Monthly':
        return start_date + timedelta(days=30)
    return None
