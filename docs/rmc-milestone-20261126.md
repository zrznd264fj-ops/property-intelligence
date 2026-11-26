# RMC reconciliation on 26 November 2026

The recovered master index links numbered HTML reports 1 and 2. Numbered
reports 3–21 were not found in the linked Page, source backup, or source repo
tree. The related private RMC repository has a different series of GitHub
Actions acquisition artifacts. For audit purposes, the first 2,100 slots are
grouped as 21 consecutive 100-company slices. Do not treat these slices as
proof the missing numbered HTML reports were recovered.

Use `scripts/stage_rmc_batch_reconciliation.py` with the manifest-verified
source backup and a current GitHub artifact list. The first 21 acquisition
slices have 25 registered artifacts. Checkpoint evidence indexes cover 2,099
of 2,100 companies. Company 00974525 was explicitly omitted from the artifact
at offset 2000. Original artifact IDs and SHA-256 values are preserved in the
audit. The normalized indexes reference the intact evidence archive and do not
purport to be copies of original documents.

The audited starting state contained 177 company snapshots and 169 checkpoint
officer evidence indexes for these acquisition slices. Recovery added 1,923
company snapshots and 1,930 evidence indexes. Unallocated historical UK records
have their own raw coverage scope and preserve prior sources. Recoverable
already-live identities and evidence indexes are left in place. An audit row
is immutable on replay so it preserves the original before-and-after result.

The former RMC map's `a478812e9d` revision (also `f48e82ac26`,
`7faf6395a7` and `db65d3c199`) shows 1,111 under With saved research evidence.
It subtracts rows with a Coverage label of Inventory only from all rows.
The original assets reproduce 100 Batch 1 evidence labels and 1,011 Batch 2
evidence labels, across the 139,644-row inventory. Seven rows had a populated
building field at that revision, which does not verify their building links.

The current dashboard counts distinct live company identities separately from
company numbers with source-linked officer, filing or property evidence.
Identity-only profiles do not qualify as research evidence. Verified links
come from the accepted relational evidence register and can be historical;
outreach-ready counts only actionable RMC/RTM opportunities. Review outcomes
record the signed-in reviewer's disposition without changing evidence status
or contacting anybody.

The current Companies House pages for 00974525 were reachable and the profile
showed dissolved. The current register observation is stored separately under
`historical-evidence:00974525:current-register`. The original offset-2000
artifact omission remains visible in the audit. Replaying slice 21 added no
company snapshots, evidence indexes or audit rows.

Live workflow 45725082877 wrote England 00641339 and Wales 00707256. Durable
run IDs were 2a6a7de8-3e99-4e44-b97a-89a6dd0d6002 and
d94f4d91-da9b-4f08-b5f1-763098e848e1, respectively. The next candidates at
verification were 00655838 and 01012959. Workflow 45733386482 replayed the two
completed selections and wrote zero new versions, leaving both checkpoints
intact. The deployed dashboard read the same data via the authenticated
service health check. The signed-in review form still needs browser verification.
