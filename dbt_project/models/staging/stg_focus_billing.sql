select
    cast(BillingPeriodStart as date) as billing_date,
    coalesce(
        cast(BillingAccountId as varchar),
        cast(ProviderName as varchar),
        'unknown'
    ) as billing_account,
    coalesce(cast(ProviderName as varchar), 'unknown') as provider_name,
    coalesce(cast(ServiceCategory as varchar), 'Uncategorized') as service_category,
    cast(EffectiveCost as double) as effective_cost
from read_parquet('../data/focus/*.parquet')
