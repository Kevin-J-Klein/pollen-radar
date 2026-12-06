-- Grain: pollen station x pollen type x year.
-- Season dates plus frost during the season: frost while trees are flowering
-- is the classic late-frost risk for fruit growers.

with season as (

    select * from {{ ref('int_pollen_season') }}

),

weather_in_season as (

    select
        s.pollen_station_abbr,
        s.param_code,
        s.season_year,
        count(w.measurement_date)                                                  as weather_days,
        sum(case when w.temp_min_c < {{ var('frost_threshold_c') }} then 1 else 0 end) as frost_days,
        min(w.temp_min_c)                                                          as min_temp_c
    from season as s
    left join {{ ref('station_mapping') }} as m
        on m.pollen_station_abbr = s.pollen_station_abbr
    left join {{ ref('stg_meteoswiss__weather_daily') }} as w
        on w.weather_station_abbr = m.weather_station_abbr
       and w.measurement_date between s.season_start and s.season_end
    group by s.pollen_station_abbr, s.param_code, s.season_year

)

select
    s.pollen_station_abbr,
    s.param_code,
    s.season_year,
    s.annual_sum,
    s.season_start,
    s.season_end,
    {{ dbt.datediff('s.season_start', 's.season_end', 'day') }} + 1 as season_length_days,
    s.peak_date,
    s.peak_concentration,
    case when w.weather_days > 0 then w.frost_days end as frost_days_in_season,
    w.min_temp_c                                        as min_temp_in_season_c
from season as s
left join weather_in_season as w
    on  w.pollen_station_abbr = s.pollen_station_abbr
    and w.param_code = s.param_code
    and w.season_year = s.season_year
