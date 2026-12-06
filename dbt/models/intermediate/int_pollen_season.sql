-- Pollen season per station, pollen type and year.
-- Definition: season runs from the day the cumulative pollen sum reaches
-- season_start_share (5%) of the annual sum until it reaches season_end_share (95%).

with daily as (

    select
        pollen_station_abbr,
        param_code,
        year(measurement_date) as season_year,
        measurement_date,
        coalesce(concentration, 0) as concentration
    from {{ ref('int_pollen_daily_long') }}

),

cumulative as (

    select
        *,
        sum(concentration) over (
            partition by pollen_station_abbr, param_code, season_year
            order by measurement_date
            rows between unbounded preceding and current row
        ) as cum_sum,
        sum(concentration) over (
            partition by pollen_station_abbr, param_code, season_year
        ) as annual_sum,
        row_number() over (
            partition by pollen_station_abbr, param_code, season_year
            order by concentration desc, measurement_date
        ) as peak_rank
    from daily

),

shares as (

    select
        *,
        cum_sum / nullif(annual_sum, 0) as cum_share
    from cumulative
    where annual_sum > 0

)

select
    pollen_station_abbr,
    param_code,
    season_year,
    max(annual_sum)                                                                   as annual_sum,
    min(case when cum_share >= {{ var('season_start_share') }} then measurement_date end) as season_start,
    min(case when cum_share >= {{ var('season_end_share') }}   then measurement_date end) as season_end,
    max(case when peak_rank = 1 then measurement_date end)                            as peak_date,
    max(case when peak_rank = 1 then concentration end)                               as peak_concentration
from shares
group by pollen_station_abbr, param_code, season_year
