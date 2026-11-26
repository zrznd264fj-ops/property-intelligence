-- Postcodes.io postcode centroids, checked 26 November 2026.
-- Address evidence: existing lead evidence for Princes Gate and Box Corner.
-- Ballard: https://www.getthedata.com/postcode/BH19-1QZ
-- Ashley Park: APRA estate road list and Elmbridge planning record 2020/0832.
-- Glan Y Nant Court: https://www.getthedata.com/postcode/CF14-1AR
with located(lead_key,latitude,longitude,precision) as (
    values
    ('rmc:00556457:57-princes-gate',51.499213,-0.173693,'SW7 2PG postcode centroid. Freehold link recorded. Managing role unconfirmed.'),
    ('rmc:00497301:box-corner',51.441445,-0.345837,'TW2 5QX postcode centroid. Management scope unconfirmed.'),
    ('rmc:00348003:ballard-estate',50.622439,-1.955609,'Representative estate postcode BH19 1QZ. Historical link. Current role unconfirmed.'),
    ('rmc:00567902:ashley-park',51.381850,-0.422023,'Representative estate street postcode KT12 1ET. Estate extent and precise management scope unconfirmed.'),
    ('rmc:12606798',51.514760,-3.218272,'CF14 1AR postcode centroid. Candidate RTM link. Appointment unconfirmed.')
)
update intelligence.commercial_lead as lead
set latitude=located.latitude,longitude=located.longitude,location_precision=located.precision
from located where lead.lead_key=located.lead_key and lead.workflow='rmc_rtm'
  and lead.latitude is null and lead.longitude is null
returning lead.lead_key,lead.latitude,lead.longitude;
