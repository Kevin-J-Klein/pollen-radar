-- Grain: pollen station x day x pollen type, with the weather of the assigned station.
-- Main table for the Power BI report.

select
    p.pollen_station_abbr,
    p.measurement_date,
    p.param_code,
    p.concentration,
    w.temp_mean_c,
    w.temp_min_c,
    w.temp_max_c,
    w.precip_mm,
    case
        when w.temp_min_c is null then null
        when w.temp_min_c < {{ var('frost_threshold_c') }} then 1
        else 0
    end as is_frost_day
from {{ ref('int_pollen_daily_long') }} as p
left join {{ ref('station_mapping') }} as m
    on m.pollen_station_abbr = p.pollen_station_abbr
left join {{ ref('stg_meteoswiss__weather_daily') }} as w
    on w.weather_station_abbr = m.weather_station_abbr
   and w.measurement_date = p.measurement_date
