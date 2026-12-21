"""Grant admin role to an existing account explicitly listed in FINDBACK_ADMIN_EMAILS."""
import sys
from app.database.session import get_session_factory, init_db
from app.models.user import User
from app.config import settings

if len(sys.argv) != 2:
    raise SystemExit("Usage: python provision_admin.py user@example.edu")
email = sys.argv[1].strip().lower()
allowed = {value.strip().lower() for value in settings.ADMIN_EMAILS.split(",") if value.strip()}
if email not in allowed:
    raise SystemExit("Refusing: email must be explicitly listed in FINDBACK_ADMIN_EMAILS")
init_db()
db = get_session_factory()()
try:
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        raise SystemExit("User does not exist; register first, then provision")
    user.is_admin = True
    db.commit()
    print(f"Administrator role granted to existing account {email}")
finally:
    db.close()
