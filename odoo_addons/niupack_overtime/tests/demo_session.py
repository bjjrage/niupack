"""Create a browser session for a fictitious role in an isolated Odoo 17 database."""
import json
import os
import re
import subprocess
from urllib.parse import urlsplit


ROLES = {
    "produccion": "demo_production",
    "tablet": "demo_tablet",
    "jose": "demo_jose_user",
    "ana": "demo_ana_user",
    "admin": "demo_admin",
    "rrhh": "demo_hr",
}

SHELL_CODE = """
import os
from odoo.http import get_default_session, root

role_id = os.environ["NIUPACK_SESSION_ROLE_ID"]
if not env.cr.dbname.startswith("niupack_overtime_"):
    raise RuntimeError("Use a dedicated demo database")
if role_id not in {"demo_production", "demo_tablet", "demo_jose_user", "demo_ana_user", "demo_admin", "demo_hr"}:
    raise RuntimeError("Unknown demo role")
user = env.ref("niupack_overtime." + role_id)
if not user.active or not user.login.endswith(".overtime.demo"):
    raise RuntimeError("The demo profile is unavailable")
session = root.session_store.new()
session.update(get_default_session(), pre_uid=user.id, pre_login=user.login)
session.finalize(env)
root.session_store.save(session)
print("NIUPACK_DEMO_SESSION=" + session.sid)
"""


def create_demo_session(role, base):
    endpoint = urlsplit(base)
    hostname = endpoint.hostname or ""
    if endpoint.scheme != "http" or not (
        hostname in {"127.0.0.1", "localhost"} or hostname.endswith(".localhost")
    ):
        raise ValueError("The demo browser must use a local Odoo URL.")
    command = json.loads(os.environ["NIUPACK_DEMO_ODOO_SHELL"])
    process = subprocess.run(command, input=SHELL_CODE, text=True, capture_output=True, check=True,
                             timeout=35, env={**os.environ, "NIUPACK_SESSION_ROLE_ID": ROLES[role]})
    match = re.search(r"^NIUPACK_DEMO_SESSION=([A-Za-z0-9_-]{20,128})$", process.stdout, re.M)
    if not match:
        raise RuntimeError("Odoo did not create a demo session.")
    return match[1]