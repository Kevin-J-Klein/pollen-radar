select
    param_code,
    taxon_latin,
    taxon_de,
    taxon_en,
    plant_group
from {{ ref('pollen_taxa') }}
