begin;
select pg_advisory_xact_lock(hashtext('charm-commercial-pilot-20261125'));

insert into intelligence.source (id, workflow, name) values
('research:rmc:commercial-pilot','rmc_rtm','RMC property evidence review'),
('research:planning:commercial-pilot','planning','Planning milestone and contact review'),
('research:housing:commercial-pilot','housing_association','Housing scheme and procurement route review')
on conflict (id) do nothing;

insert into intelligence.coverage_scope (source_id,area_code,country) values
('research:rmc:commercial-pilot','woking','England'),
('research:planning:commercial-pilot','east-hemel','England'),
('research:planning:commercial-pilot','ebbsfleet','England'),
('research:housing:commercial-pilot','adur','England')
on conflict (source_id,area_code) do nothing;

insert into intelligence.raw_record (source_id,area_code,external_id,source_url,body)
select source_id,area_code,external_id,url,convert_to(jsonb_build_object(
    'type','reviewed source summary','checked','2026-11-25','observation',observation)::text,'UTF8')
from (values
('research:rmc:commercial-pilot','woking','company-property:06249269:enterprise-place',
 'https://asramsay.com/enterprise-place',
 'The contractor case study identifies CSE Residents Property Management Limited on the Enterprise Place residential block cladding project in Woking. It describes completed works.'),
('research:planning:commercial-pilot','east-hemel','east-hemel:outline-and-stewardship',
 'https://www.thecrownestate.co.uk/news/the-crown-estate-submits-plans-for-major-east-hemel-development',
 'The Crown Estate says it submitted the proposal to both councils for up to 4,000 homes and identifies long-term stewardship as central to the plans.'),
('research:planning:commercial-pilot','ebbsfleet','edc-26-0172:masterplan-submitted',
 'https://ebbsfleetgardencity.org.uk/2026/10/28/next-steps-for-ebbsfleet-central-area-masterplan-and-area-design-code/',
 'EDC reports submission of the first-phase masterplan and design code, after March outline permission, and expects determination in 2027.'),
('research:housing:commercial-pilot','adur','southern-housing:wharf-twenty-one',
 'https://www.southernhousing.org.uk/latest-news/2025/new-homes-shortlisted-at-inside-housing-development-awards',
 'Southern Housing identifies Wharf Twenty One as a three-phase development of 587 homes. Its published phase two forecast is historical; a current tender was not established.')
) as v(source_id,area_code,external_id,url,observation)
on conflict (source_id,area_code,external_id,body_sha256) do nothing;

do $$
declare
    company_number text;
    company_name text;
    org bigint;
    building bigint;
    association bigint;
    evidence_raw bigint;
begin
    for company_number,company_name in
      select split_part(r.external_id,':',2),convert_from(r.body,'UTF8')::jsonb->>'company_name'
      from intelligence.raw_record r
      where r.source_id='companies-house:rmc-rtm:profiles'
        and r.external_id in ('companies:06249269','companies:06383456')
      order by r.id
    loop
      if not exists (select 1 from intelligence.organisation_identifier where scheme='companies_house' and identifier=company_number) then
        insert into intelligence.organisation(name) values (company_name) returning id into org;
        insert into intelligence.organisation_identifier(scheme,identifier,organisation_id)
        values ('companies_house',company_number,org);
      end if;
    end loop;
    select organisation_id into strict org from intelligence.organisation_identifier
    where scheme='companies_house' and identifier='06249269';
    select min(id) into building from intelligence.property
    where address='Enterprise Place, 175 Church Street East, Woking, GU21 6AG' and country='England';
    if building is null then
      insert into intelligence.property(address,country,latitude,longitude)
      values ('Enterprise Place, 175 Church Street East, Woking, GU21 6AG','England',51.321656,-0.555276) returning id into building;
    end if;
    insert into intelligence.property_organisation(property_id,organisation_id,role)
    values (building,org,'historical management association')
    on conflict (property_id,organisation_id,role) do nothing;
    select id into strict association from intelligence.property_organisation
    where property_id=building and organisation_id=org and role='historical management association';
    select id into strict evidence_raw from intelligence.raw_record
    where source_id='research:rmc:commercial-pilot' and external_id='company-property:06249269:enterprise-place';
    insert into intelligence.evidence(association_id,raw_record_id,decision,reviewer,rationale,locator)
    select association,evidence_raw,'verified','Charm research pilot',
      'Contractor and historical council evidence identify the company and building. Current appointment and ownership are unresolved.',
      'Project heading and contractor case summary'
    where not exists(select 1 from intelligence.evidence where association_id=association and raw_record_id=evidence_raw);
end $$;

insert into intelligence.commercial_lead (
    lead_key,workflow,status,organisation,scope,scale,evidence_url,supporting_url,contact_url,
    contact_route,reason,next_action,last_checked,latitude,longitude,location_precision,
    evidence_score,fit_score,scale_score,timing_score)
values
('planning:ebbsfleet-central-east','planning','actionable opportunity','Ebbsfleet Development Corporation',
 'Ebbsfleet Central East, Kent','About 2,100 homes across the wider outline scheme; first-phase total unverified',
 'https://ebbsfleetgardencity.org.uk/2026/10/28/next-steps-for-ebbsfleet-central-area-masterplan-and-area-design-code/',
 'https://ebbsfleetgardencity.org.uk/2026/03/20/next-phase-of-ebbsfleet-central-east-moves-forward-after-planning-milestone/',
 'https://ebbsfleetgardencity.org.uk/who-we-are/contact-us/','hello@ebbsfleetdc.org.uk',
 'The first-phase masterplan and design code are submitted under EDC/26/0172. Detailed plot design and estate handover arrangements are still relevant to future delivery.',
 'Ask EDC to route Liam to the regeneration delivery team and confirm who will decide estate management before detailed applications. Monitor the 2027 decision.',
 '2026-11-25',null,null,null,3,3,3,3),
('planning:east-hemel-hempstead-crown-estate','planning','actionable opportunity','The Crown Estate',
 'East Hemel Hempstead, Hertfordshire','Up to 4,000 proposed homes across both council areas',
 'https://www.thecrownestate.co.uk/news/the-crown-estate-submits-plans-for-major-east-hemel-development',
 'https://www.stalbans.gov.uk/land-east-hemel-hempstead-application-520251964',
 'https://www.thecrownestate.co.uk/contact-us','enquiries@thecrownestate.co.uk',
 'The applicant says long-term stewardship is central to the submitted outline scheme. This is an early opportunity to discuss its approach while delivery arrangements are being developed.',
 'Ask for the Strategic Land team, confirm the stewardship brief and monitor Dacorum 25/02916/MOA and St Albans 5/2025/1964 as one scheme.',
 '2026-11-25',null,null,null,3,3,3,2),
('rmc:06249269:enterprise-place','rmc_rtm','researched prospect','CSE Residents Property Management Limited',
 'Enterprise Place, 175 Church Street East, Woking, GU21 6AG','129 homes in the historical single-block evidence; current count unverified',
 'https://asramsay.com/enterprise-place','https://woking.moderngov.co.uk/mgAi.aspx?ID=24873',
 null,null,'Historical council and contractor evidence link the company to the block. The contractor describes completed remediation.',
 'Confirm the current board or managing agent, current residential count and any service review. Do not infer a managing-agent change from the historic work.',
 '2026-11-25',51.321656,-0.555276,'Postcode centroid',3,3,2,0),
('rmc:06383456','rmc_rtm','researched prospect','Q (Chester Green) Management Company Limited',
 'Chester Green, Derby. Managed building unconfirmed','Unknown',
 'https://find-and-update.company-information.service.gov.uk/company/06383456',
 'https://find-and-update.company-information.service.gov.uk/company/06383456/filing-history',
 null,null,'Companies House confirms an active company. The managed building and current remit still need independent evidence.',
 'Check incorporation and lease documents for a site reference, then corroborate it independently. Keep the registered office separate.',
 '2026-11-25',null,null,null,1,2,0,0),
('housing:southern-housing:wharf-twenty-one','housing_association','researched prospect','Southern Housing',
 'Wharf Twenty One, Shoreham-by-Sea','587 homes across three phases, as reported by the provider',
 'https://www.southernhousing.org.uk/latest-news/2025/new-homes-shortlisted-at-inside-housing-development-awards',null,
 'https://www.southernhousing.org.uk/about-us/procurement','Southern Housing supplier and tender portal',
 'The provider confirms the named development. Current handover timing or a relevant procurement requirement remains unresolved.',
 'Check the latest phase handover status and the supplier portal for a specific estate or communal-services opportunity.',
 '2026-11-25',null,null,null,2,2,3,0)
on conflict (lead_key) do nothing;

update intelligence.research_job j set payload=j.payload || jsonb_build_object(
    'missing_fact',case r.external_id when 'companies:06249269'
        then 'Current management appointment, unit count and approach trigger'
        else 'Managed building and independent evidence of current remit' end,
    'next_source',case r.external_id when 'companies:06249269'
        then 'https://find-and-update.company-information.service.gov.uk/company/06249269/filing-history'
        else 'https://find-and-update.company-information.service.gov.uk/company/06383456/filing-history' end)
from intelligence.raw_record r
where j.source_id=r.source_id and j.payload->>'raw_record_id'=r.id::text
  and r.source_id='companies-house:rmc-rtm:profiles'
  and r.external_id in ('companies:06249269','companies:06383456') and j.state='queued';
commit;
