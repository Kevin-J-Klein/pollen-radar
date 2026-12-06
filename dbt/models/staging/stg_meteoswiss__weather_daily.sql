-- Grain: one row per weather station and day. Latest load wins.

with ranked as (

    select
        *,
        row_number() over (
            partition by station_abbr, reference_timestamp
            order by _loaded_at desc, _source_file desc
        ) as rn
    from {{ source('bronze', 'bronze_weather_daily') }}

)

select
    upper(trim(station_abbr))                    as weather_station_abbr,
    {{ meteoswiss_date('reference_timestamp') }} as measurement_date,
    {{ to_float('tre200d0') }}                   as temp_mean_c,   -- air temp 2 m, daily mean
    {{ to_float('tre200dn') }}                   as temp_min_c,    -- air temp 2 m, daily minimum
    {{ to_float('tre200dx') }}                   as temp_max_c,    -- air temp 2 m, daily maximum
    {{ to_float('rre150d0') }}                   as precip_mm,     -- precipitation, daily total
    _loaded_at
from ranked
where rn = 1
