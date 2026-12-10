# ADR-0009: Typed net member roles

Status: accepted (2026-12-10). Amends ADR-0007 decision 5 (Net node). Model v0.3.

## Context
A Net (ADR-0007) links two or more ports, but its members were a flat list of port ids.
Many nets need to know what each member does on the net: on an I2C bus, which ports carry
SDA and which SCL; on a power rail, which port supplies and which loads; on a shared shaft,
which component drives. TASK-0005 worked around this by storing port ids in net
parameters (for example `sda = prt_...`). That stores a relationship as a value, which
ADR-0007 decision 2 rules out: validation cannot check it, the diff shows it as an opaque
string, and nothing stops the parameter from naming a port that is not a member.

## Decision
1. **Net types declare their roles.** `net_type(...)` gains `roles`: a mapping from role
   name to a `NetRoleSpec(port_types=None, min_members=0, max_members=None)`.
   `port_types`, when set, must be a subset of the net type's `member_port_types`
   (checked at registration, `RegistryError`). Role names are local to the net type
   (`sda`, not `electronics.sda`).
2. **Each member carries its role.** `Net.members` becomes a tuple of
   `NetMember(port_id, role: str | None = None)`. JSON: `{"port_id": "prt_...", "role": "sda"}`.
   Plain port-id strings are no longer accepted (no stored data exists yet).
3. **Core validates roles** before the net type's validator runs:
   - net type declares roles, member has none: `net.role_missing` (error)
   - role not declared by the net type: `net.role_unknown` (error)
   - role given on a net type that declares no roles: `net.role_not_allowed` (error)
   - member's port type not allowed for its role: `net.role_port_type` (error)
   - member count for a role outside `min_members..max_members`: `net.role_count` (error,
     names the net and the role's member ports)
   All name the net node and the offending port ids. If any role finding is raised, the
   net type's validator is skipped for that net, so validators can rely on valid roles.
4. **`NetContext` exposes roles**: `members_with_role(role) -> tuple[(component, port, spec)]`
   and `role_of(port_id)`. Net validators and generators use these instead of net parameters.
5. **Diff and describe** show member role changes, for example
   `~ net_i2c.members[prt_mcu_21].role: scl -> sda`. A role change is a change to the Net
   node (stamped, affects impact like any other Net change).
6. Roles do not change propagation. `coupled_properties` remain per net type.

## Alternatives considered
- **Role on an edge from port to net.** Rejected: ports are not nodes (ADR-0007 decision
  13), so no edge can start at a port. Making ports nodes is a far larger change, deferred
  until findings with `port_ids` prove insufficient.
- **Role as a port property.** Rejected: the same port type can play different roles on
  different nets, and the role belongs to the membership, not to the port.
- **Keep net parameters holding port ids.** Rejected for the reasons in Context.

## Consequences
- Core stays domain-agnostic: it knows roles exist and checks counts and port types, not
  what any role means. Core tests use a fixture net type, not an electrical one.
- Packs migrate: `electronics` declares roles on its net types (I2C `sda`/`scl`, power
  rails as needed) and its validators read roles; `firmware` reads pin assignments through
  roles. The two packs still meet only through the model.
- Fixtures R2 (and any other net users) are migrated through change sets.
