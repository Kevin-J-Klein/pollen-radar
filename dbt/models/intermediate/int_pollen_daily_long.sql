-- Unpivot: wide (one column per pollen type) -> long (one row per station, day, pollen type).
-- Plain UNION ALL instead of UNPIVOT keeps it portable between DuckDB and T-SQL.

{% for param in var('pollen_params') %}
select
    pollen_station_abbr,
    measurement_date,
    '{{ param }}'   as param_code,
    {{ param }}     as concentration   -- pollen grains per m³ of air, daily mean 0-0 UTC
from {{ ref('stg_meteoswiss__pollen_daily') }}
{% if not loop.last %}union all{% endif %}
{% endfor %}
