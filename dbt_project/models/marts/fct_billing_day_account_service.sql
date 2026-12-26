select
    billing_date,
    billing_account,
    provider_name,
    service_category,
    sum(effective_cost) as total_effective_cost,
    count(*) as line_item_count
from {{ ref('stg_focus_billing') }}
group by 1, 2, 3, 4
