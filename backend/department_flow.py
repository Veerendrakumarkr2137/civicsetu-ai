from types import MappingProxyType


# These four departments have the highest counts in the organizer's synthetic history.
PILOT_DEPARTMENTS = ("D002", "D003", "D004", "D001")
PILOT_LEVELS = (3, 4, 5, 6)
AUTHORITY_ROLES = MappingProxyType({
    1: "supervisor", 2: "admin", 3: "department_head", 4: "district_authority",
    5: "state_authority", 6: "admin",
})
AUTHORITY_NAMES = MappingProxyType({
    1: "Department supervisor", 2: "Organization authority", 3: "Department head",
    4: "Deputy Commissioner", 5: "State authority", 6: "Organization authority",
})
REGIONAL_AUTHORITIES = ("department_head", "district_authority", "state_authority")


def department_rank(identifier):
    code = identifier.rsplit(":", 1)[-1].removeprefix("DEMO-")
    return PILOT_DEPARTMENTS.index(code) if code in PILOT_DEPARTMENTS else None


def supervised(case):
    return bool(case.policy.get("department_flow") and not case.sensitive and not case.hide_identity)
