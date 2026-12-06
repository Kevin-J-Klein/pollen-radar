-- One row per pollen station, enriched with the assigned weather station.

select
    p.station_abbr        as pollen_station_abbr,
    p.station_name        as pollen_station_name,
    p.station_canton      as canton,
    p.altitude_masl,
    p.latitude,
    p.longitude,
    m.weather_station_abbr,
    w.station_name        as weather_station_name
from {{ ref('stg_meteoswiss__stations') }} as p
left join {{ ref('station_mapping') }} as m
    on m.pollen_station_abbr = p.station_abbr
left join {{ ref('stg_meteoswiss__stations') }} as w
    on w.station_abbr = m.weather_station_abbr
   and w.station_type = 'weather'
where p.station_type = 'pollen'
