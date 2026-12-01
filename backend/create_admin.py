import getpass
from database.db import SessionLocal
from models.user import User
from models.document import Document
from utils.security import hash_password

username = input("Admin username: ")
email = input("Admin email: ")
password = getpass.getpass("Admin password: ")

db = SessionLocal()
user = db.query(User).filter(User.email == email).first()
if user:
    user.is_admin = True
    print("Existing user promoted to admin")
else:
    db.add(User(username=username, email=email,
                password=hash_password(password), is_admin=True))
    print("Admin created")
db.commit()
db.close()