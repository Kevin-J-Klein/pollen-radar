{#
  Small helpers that keep the SQL portable between DuckDB (local/CI)
  and Microsoft Fabric Data Warehouse (T-SQL).
#}

{# Use the custom schema name as-is (silver / gold) instead of <target>_<custom>. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}


{# MeteoSwiss timestamps look like '31.12.2025 00:00' (UTC). Daily data -> date. #}
{% macro meteoswiss_date(col) -%}
    cast(concat(substring({{ col }}, 7, 4), '-', substring({{ col }}, 4, 2), '-', substring({{ col }}, 1, 2)) as date)
{%- endmacro %}


{# Empty string = missing value in MeteoSwiss CSVs. #}
{% macro to_float(col) -%}
    cast(nullif(trim({{ col }}), '') as {{ dbt.type_float() }})
{%- endmacro %}
