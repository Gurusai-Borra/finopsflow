{{ config(materialized='table') }}

with billing as (
    select
        billing_date,
        billing_account,
        provider_name,
        service_category,
        total_effective_cost,
        line_item_count
    from {{ ref('fct_billing_day_account_service') }}
),

telemetry as (
    select
        cast(date as date) as telemetry_date,
        coalesce(free_users, 0) as free_users,
        coalesce(premium_users, 0) as premium_users,
        coalesce(free_users, 0) + coalesce(premium_users, 0) as total_active_users,
        coalesce(free_users, 0) + (3 * coalesce(premium_users, 0)) as weighted_user_units
    from {{ source('finops_raw', 'raw_telemetry_dau') }}
),

joined as (
    select
        b.billing_date,
        b.billing_account,
        b.provider_name,
        b.service_category,
        b.line_item_count,
        b.total_effective_cost,
        t.free_users,
        t.premium_users,
        t.total_active_users,
        t.weighted_user_units,
        case when t.telemetry_date is not null then true else false end as has_telemetry_match
    from billing as b
    left join telemetry as t
        on b.billing_date = t.telemetry_date
)

select
    billing_date,
    billing_account,
    provider_name,
    service_category,
    line_item_count,
    round(total_effective_cost, 4) as total_effective_cost,
    free_users,
    premium_users,
    total_active_users,
    round(total_effective_cost / nullif(total_active_users, 0), 6) as blended_cost_per_active_user,
    round((total_effective_cost * (free_users::double / nullif(weighted_user_units, 0))) / nullif(free_users, 0), 6) as allocated_cost_per_free_user,
    round((total_effective_cost * (3.0 * premium_users::double / nullif(weighted_user_units, 0))) / nullif(premium_users, 0), 6) as allocated_cost_per_premium_user,
    has_telemetry_match
from joined
