with latest as (
 select distinct on (area_code, external_id) area_code as authority, external_id as reference,
   convert_from(body, 'UTF8')::jsonb as application, source_url
 from intelligence.raw_record
 where source_id = 'gla-planning-london-datahub'
 order by area_code, external_id, id desc
), candidates as (
 select authority, reference, application, source_url,
   max(replace(m[1], ',', '')::bigint) as quoted_units
 from latest
 cross join lateral regexp_matches(application->>'description',
   '\m([0-9][0-9,]{0,8})\s+(?:new\s+)?(homes|dwellings|flats|apartments|residential units)\M', 'gi') m
 where coalesce(application->>'application_type','') !~* 'observations|consultation|amendment|condition'
   and coalesce(application->>'description','') !~* '^\s*(details of|discharge of|observation to|non.material amendment|variation of)'
   and (replace(m[1], ',', '')::bigint >= 50 or
      (lower(m[2]) in ('flats','apartments') and replace(m[1], ',', '')::bigint >= 20))
 group by authority, reference, application, source_url
)
select authority, reference, quoted_units, application->>'status' as stage,
 application->>'site_name' as site, application->>'postcode' as postcode,
 application#>>'{application_details,lead_developer_company_name}' as developer_unverified,
 application->>'url_planning_app' as council_url, source_url
from candidates order by quoted_units desc, authority, reference;
