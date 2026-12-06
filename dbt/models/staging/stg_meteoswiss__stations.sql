-- Pollen and weather station metadata in one table.

{% set cols %}
    upper(trim(station_abbr))                       as station_abbr,
    station_name,
    station_canton,
    {{ to_float('station_height_masl') }}           as altitude_masl,
    {{ to_float('station_coordinates_wgs84_lat') }} as latitude,
    {{ to_float('station_coordinates_wgs84_lon') }} as longitude
{% endset %}

select 'pollen' as station_type, {{ cols }}
from {{ source('bronze', 'bronze_pollen_stations') }}

union all

select 'weather' as station_type, {{ cols }}
from {{ source('bronze', 'bronze_weather_stations') }}
