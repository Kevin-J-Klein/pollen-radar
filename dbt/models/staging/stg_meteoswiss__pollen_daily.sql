-- Grain: one row per pollen station and day (wide: one column per pollen type).
-- Bronze is append-only, so the same day can arrive several times
-- (historical + recent files, daily reloads). Latest load wins.

with ranked as (

    select
        *,
        row_number() over (
            partition by station_abbr, reference_timestamp
            order by _loaded_at desc, _source_file desc
        ) as rn
    from {{ source('bronze', 'bronze_pollen_daily') }}

)

select
    upper(trim(station_abbr))                as pollen_station_abbr,
    {{ meteoswiss_date('reference_timestamp') }} as measurement_date,
    {%- for param in var('pollen_params') %}
    {{ to_float(param) }}                    as {{ param }},
    {%- endfor %}
    _loaded_at
from ranked
where rn = 1
