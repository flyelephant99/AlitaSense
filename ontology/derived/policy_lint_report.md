# OBAC Policy Lint Report

- **Spec:** LX-OBAC-SPEC-001 v3.1
- **Generated:** 2026-05-09
- **Fingerprint:** `sha256:905e8df75bccaff8e9d9eb6c59b0de695690fba96c27513169f7bcde03f2304a`

## Summary

- **Predicates:** 65 total · L1=10 L2=32 L3=10 L4=13
- **Active:** 49 / 65
- **Deny rules:** 2
- **Sub-property closure:** 8 subordinate verbs → canApprove, canArchive, canDelete, canEdit, canExport, canReject, canShare, canSubscribe

- **Findings:** 0 ERROR · 2 WARN · 16 INFO

## WARN (2)

### BIND-003 (2)

- L4-07 canExport: depends on TBox extensions (M-OBAC2.2)
  - `classificationLevel (xsd:integer 1..5, 资源密级 - GB/T 22240) → M-OBAC2.2; clearanceLevel (xsd:integer 1..5, 人/Agent 净空等级) → M-OBAC2.2`
- L4-13 canSubscribe: depends on TBox extensions (M-OBAC2.2)
  - `SubscriptionRecord 类（M-OBAC2.2）; subscriptionType / startDate / endDate 数据属性（M-OBAC2.2）`

## INFO (16)

### REACH-001 (16)

- L2-03 reportsTo active but not transitively referenced by any active L4 (dead code candidate)
- L2-04 inReportingChainOf active but not transitively referenced by any active L4 (dead code candidate)
- L2-05 memberOfTeam active but not transitively referenced by any active L4 (dead code candidate)
- L2-06 leadsTeam active but not transitively referenced by any active L4 (dead code candidate)
- L2-08 leadsProject active but not transitively referenced by any active L4 (dead code candidate)
- L2-10 ownsResource active but not transitively referenced by any active L4 (dead code candidate)
- L2-12 assignedTo active but not transitively referenced by any active L4 (dead code candidate)
- L3-02 isResponsibleFor active but not transitively referenced by any active L4 (dead code candidate)
- L3-03 isSupervisorOf active but not transitively referenced by any active L4 (dead code candidate)
- L3-07 sharesContextWith active but not transitively referenced by any active L4 (dead code candidate)
- L3-08 isPeerOf active but not transitively referenced by any active L4 (dead code candidate)
- L2-22 supervisedBy active but not transitively referenced by any active L4 (dead code candidate)
- L2-23 authenticatedBy active but not transitively referenced by any active L4 (dead code candidate)
- L2-26 departmentPartOf active but not transitively referenced by any active L4 (dead code candidate)
- L2-27 parentDepartment active but not transitively referenced by any active L4 (dead code candidate)
- L2-28 teamBelongsToDepartment active but not transitively referenced by any active L4 (dead code candidate)

## Deny Rules

- **DENY-01** (canView, mask=default): 临时工不得查看薪资类资源（等保 PII 合规）
- **DENY-02** (canAudit, mask=default): 持有 CrossDomainAgentRole 的 Agent 不得审计任何资源（防外联越权）
