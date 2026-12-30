from flask import Flask, request, render_template, redirect, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from datetime import datetime
import argon2
import os

from marshmallow import Schema, fields

#Initialize app
db = SQLAlchemy()

app = Flask(__name__)

ph = argon2.PasswordHasher()

app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL")

db.init_app(app)
migrate = Migrate(app, db)

#Define Models
class Book(db.Model):
    __tablename__ = "books"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    grade_level = db.Column(db.Integer)
    edition = db.Column(db.String(50))
    status = db.Column(db.String(50), nullable=False)
    creation_datetime = db.Column(db.DateTime)
    pledged_school = db.Column(db.String(200))

    owner_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id")
    )

    owner = db.relationship("User", back_populates="owned_books")

class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    grade_level = db.Column(db.Integer)

    school = db.Column(db.String(200))
    city = db.Column(db.String(150), nullable=False)

    account_type = db.Column(db.String(30), nullable=False, server_default="student")

    owned_books = db.relationship("Book", back_populates="owner", cascade="all, delete-orphan")

    password_hash = db.Column(db.String(128))

class School(db.Model):
    __tablename__ = "schools"

    id = db.Column(db.Integer, primary_key=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    address = db.Column(db.String(300))
    city = db.Column(db.String(150))
    phone = db.Column(db.String(20))
    email = db.Column(db.String(150))
    website = db.Column(db.String(200))

    aliases = db.Column(db.String(750))

    schoolAdminID = db.Column(
        db.Integer,
        db.ForeignKey("users.id")
    )

#Marshmallow Schemas
class BookSchema(Schema):
    id = fields.Int()
    name = fields.Str()
    grade_level = fields.Int()
    edition = fields.Str()
    status = fields.Str()
    creation_datetime = fields.DateTime()
    pledged_school = fields.Str()

    owner_id = fields.Int()

class UserSchema(Schema):
    id = fields.Int()
    name = fields.Str()
    grade_level = fields.Int()
    school = fields.Str()
    city = fields.Str()

class SchoolSchema(Schema):
    id = fields.Int()
    name = fields.Str()
    address = fields.Str()
    city = fields.Str()
    phone = fields.Str()
    email = fields.Str()
    website = fields.Str()
    aliases = fields.Str()

    schoolAdminID = fields.Int()

bookschema = BookSchema()
userschema = UserSchema()
schoolschema = SchoolSchema()

#Utility Functions
def authenticate_user(id, pw):    
    if not id or not pw:
        return {'status': "failed", 'error': "Not all params provided"}
    
    user = db.session.get(User, id)
    
    if not user:
        return {'status': "failed", 'error': "Invalid credentials"}
    
    pw_hash = user.password_hash
    
    try:
        ph.verify(pw_hash, pw)
    except argon2.exceptions.VerifyMismatchError:
        return {'status': "failed", 'error': "Invalid credentials"}
    
    return {'status': "success"}

def match_schools(input_str, city):
    schools = School.query.filter_by(city=city).all()

    for school in schools:
        name = school.name

        success_return_value = [school.id, name, school.address]

        if input_str == name:
            return success_return_value

        if school.aliases:
            aliases = school.aliases.split(";")
            for alias in aliases:
                if input_str == alias:
                    return success_return_value

    return [None]

#Define endpoints
@app.route("/check_school", methods=["POST"])
def check_school():
    school_info = request.get_json()

    informal_name = str(school_info.get("school_input_name"))
    city = str(school_info.get("city"))

    result = match_schools(informal_name, city)

    if result[0]:
        #Found a matching school
        return {'status': "Success", 'school_data': result}, 200
    else:
        return {'status': "Not found"}, 404

@app.route("/adduser", methods=["POST"])
def create_new_user():
    user_info = request.get_json()

    #Gather basic account information
    name = str(user_info.get("name"))
    city = str(user_info.get("city"))
    account_type = str(user_info.get("account_type"))
    
    password_hash = ph.hash(user_info.get("password"))

    #Verify basic account information existence
    if not name or not city or not password_hash:
        return {"error": "Not all required fields provided"}, 400

    #Get the correct user ID
    prev_user_id = db.session.query(db.func.max(User.id)).scalar() 
    if prev_user_id is None:
        user_id = 1
    else:
        user_id = prev_user_id + 1

    #Create user based on account type
    if account_type == "student":
        school = str(user_info.get("school"))
        grade_level = int(user_info.get("grade_level"))
        school_id = int(user_info.get("school_id"))

        if db.session.get(School, school_id).name != school:
            return {"error": "Supplied school ID doesn't correspond with name"}, 400

        new_user = User(
            id = user_id,
            name = name,
            grade_level = grade_level,
            school = school,
            city = city,
            password_hash = password_hash
        )
    else:
        new_user = User(
            id = user_id,
            name = name,
            city = city,
            account_type = account_type,
            password_hash = password_hash
        )

    #Add user to DB
    db.session.add(new_user)
    db.session.commit()

    return {"message": "User added successfully", "user_id": user_id}, 201

@app.route("/addschool", methods=["POST"])
def create_new_school():
    school_info = request.get_json()

    #Gather basic school information
    name = str(school_info.get("name"))
    address = str(school_info.get("address"))
    city = str(school_info.get("city"))
    phone = str(school_info.get("phone"))
    email = str(school_info.get("email"))
    schoolAdminID = int(school_info.get("schoolAdminID"))

    #Verify basic school information existence
    if not name or not address or not city or not phone or not email:
        return {"error": "Not all required fields provided"}, 400

    #Get additional optional school information if available
    if school_info.get("variations"):
        aliases = str(school_info.get("variations"))

    if school_info.get("website"):
        website = str(school_info.get("website"))

    #Get the correct school ID
    prev_school_id = db.session.query(db.func.max(School.id)).scalar()
    if prev_school_id is None:
        school_id = 1
    else:
        school_id = prev_school_id + 1

    #Create the school
    new_school = School(
        id = school_id,
        name = name,
        address = address,
        city = city,
        phone = phone,
        email = email,
        schoolAdminID = schoolAdminID
    )

    #Add optional fields to the school
    try:
        new_school.aliases = aliases
    except UnboundLocalError:
        pass

    try:
        new_school.website = website
    except UnboundLocalError:
        pass

    #Add school to DB
    db.session.add(new_school)
    db.session.commit()

    return {"message": "School added successfully", "school_id": school_id}, 201    

@app.route("/user/<int:user_id>/addbook", methods=["POST"])
def add_book_to_user(user_id):
    prev_book_id = db.session.query(db.func.max(Book.id)).scalar()
        
    if prev_book_id is None:
        book_id = 1
    else:
        book_id = prev_book_id + 1

    name = request.args.get("name")
    grade_level = request.args.get("grade_level")
    edition = request.args.get("edition")
    status = request.args.get("status")
    creation_datetime = datetime.now()

    credentials = request.get_json()
    authentication = authenticate_user(credentials.get("user_id"), credentials.get("user_pw"))

    if authentication['status'] == "failed":
        return {"error": "Invalid credentials"}, 403

    if not name or not status:
        return {"error": "Not all required fields provided"}, 400

    new_book = Book(
        id = book_id,
        name = name,
        grade_level = grade_level,
        edition = edition,
        status = status,
        creation_datetime = creation_datetime,
        owner_id = user_id
    )

    db.session.add(new_book)
    db.session.commit()

    return {"message": "Book created successfully"}, 201

@app.route("/user/<int:user_id>/removebook/<int:book_id>", methods=["POST"])
def remove_book_from_user(user_id, book_id):
    user = db.session.get(User, user_id)
    book = db.session.get(Book, book_id)

    credentials = request.get_json()
    authentication = authenticate_user(credentials.get("user_id"), credentials.get("user_pw"))

    if authentication['status'] == "failed":
        return {'error': "Invalid credentials"}, 403

    db.session.delete(book)

    db.session.commit()

    return {"Deletion Successful": "The book was successfully deleted from the user's account."}, 200

@app.route("/<string:city>/find_match/<string:book_name>", methods=["GET"])
@app.route("/<string:city>/find_match/<string:book_name>/edition/<int:book_edition>", methods=["GET"])
def main_book_search(book_name, city, book_edition=1):
    possible_receivers = User.query.filter_by(city=city).join(Book).filter(Book.name == book_name, Book.edition == str(book_edition), Book.status == "wanted").all()

    schools_need_list = {}
    for receiver in possible_receivers:
        try:
            school_stu_needed_count = schools_need_list[receiver.school][0]
        except KeyError:
            school_stu_needed_count = 0

        if school_stu_needed_count:
            school_stu_needed_count += 1
        else:
            school_stu_needed_count = 1

        school_adminID = School.query.filter_by(name=receiver.school, city=city).first().schoolAdminID
        schools_need_list[receiver.school] = [school_stu_needed_count, school_adminID]

    return jsonify(schools_need_list), 200

@app.route("/from/<int:giver_id>/to/<string:school_name>/pledge/<string:book_name>", methods=["GET"])
@app.route("/from/<int:giver_id>/to/<string:school_name>/pledge/<string:book_name>/edition/<int:book_edition>", methods=["GET"])
def pledge_book(giver_id, school_name, book_name, book_edition=1):
    credentials = request.get_json()
    authentication = authenticate_user(credentials.get("user_id"), credentials.get("user_pw"))

    if authentication['status'] == "failed":
        return {'error': "Invalid credentials"}, 403

    earliest_receiver = User.query.filter_by(school=school_name).join(Book).filter(Book.name == book_name, Book.edition == str(book_edition), Book.status == "wanted").order_by(Book.creation_datetime).first()

    target_book = Book.query.filter_by(name=book_name, edition=str(book_edition), status="wanted").join(User).filter(User.id == earliest_receiver.id).first()
    target_book.status = "in fulfillment"

    giver_book = Book.query.filter_by(name=book_name, edition=str(book_edition)).join(User).filter(User.id == giver_id).first()
    giver_book.status = "fulfilling"
    giver_book.pledged_school = school_name

    db.session.commit()

    return {"Success": "The book has been successfully pledged."}, 200

@app.route("/deliver_book/<int:book_id>", methods=["POST"])
def deliver_book(book_id):
    giver_book = db.session.get(Book, book_id)

    credentials = request.get_json()
    authentication = authenticate_user(credentials.get("user_id"), credentials.get("user_pw"))

    if authentication['status'] == "failed":
        return {"error": "Invalid credentials"}, 403

    receiver_book = Book.query.filter_by(name=giver_book.name, edition=str(giver_book.edition)).join(User).filter(User.school == giver_book.pledged_school).order_by(Book.creation_datetime).first()

    receiver_book.status = "delivered"
    giver_book.status = "donated"

    db.session.commit()

    return {"Success": "The book has been successfully marked as delivered."}, 200

@app.route("/confirm_delivery/<int:book_id>", methods=["POST"])
def confirm_book_delivery(book_id):
    book = db.session.get(Book, book_id)

    credentials = request.get_json()
    authentication = authenticate_user(credentials.get("user_id"), credentials.get("user_pw"))

    if authentication['status'] == "failed":
        return {"error": "Invalid credentials"}, 403

    book.status = "owned"

    db.session.commit()

    return {"Success": "The book is officially in your possession."}, 200

@app.route("/user/<int:user_id>", methods=["GET"])
def get_user_info(user_id):
    user = db.session.get(User, user_id)

    credentials = request.get_json()
    authentication = authenticate_user(credentials.get("user_id"), credentials.get("user_pw"))
    
    if authentication['status'] == "failed":
        return {"error": "Invalid credentials"}, 403

    return_data = {}
    return_data['name'] = user.name
    return_data['grade_level'] = user.grade_level
    return_data['school'] = user.school
    return_data['city'] = user.city
    return_data['account_type'] = user.account_type

    return jsonify(return_data), 200

@app.route("/school_info/admin_id/<int:admin_id>", methods=["GET"])
def get_school_info(admin_id):
    school = School.query.filter_by(schoolAdminID=admin_id).first()

    credentials = request.get_json()
    authentication = authenticate_user(credentials.get("user_id"), credentials.get("user_pw"))

    if authentication['status'] == "failed":
        return {'error': "Invalid credentials"}, 403

    return_data = {}
    return_data['name'] = school.name
    return_data['address'] = school.address
    return_data['phone'] = school.phone
    return_data['email'] = school.email
    return_data['website'] = school.website
    return_data['aliases'] = school.aliases
    return_data['city'] = school.city

    return jsonify(return_data), 200

@app.route("/school_info/<string:school_name>/city/<string:city>", methods=["GET"])
def get_school_info_from_name(school_name, city):
    school = School.query.filter_by(name=school_name, city=city).first()

    credentials = request.get_json()
    authentication = authenticate_user(credentials.get("user_id"), credentials.get("user_pw"))
    
    if authentication['status'] == "failed":
        return {'error': "Invalid credentials"}, 403
    
    return_data = {}
    return_data['name'] = school.name
    return_data['address'] = school.address
    return_data['phone'] = school.phone
    return_data['email'] = school.email
    return_data['website'] = school.website
    return_data['aliases'] = school.aliases
    return_data['city'] = school.city
    
    return jsonify(return_data), 200

@app.route("/authuser", methods=["POST"])
def authuser():
    credentials = request.get_json()
    userid = int(credentials.get("userid"))
    password = str(credentials.get("password"))

    result = authenticate_user(userid, password)

    if result['status'] == "success":
        return {"message": "User successfully authorized"}, 200
    elif result['status'] == "failed":
        if result['error'] == "Not all params provided":
            return {"error": "Not all required data provided"}, 400
        elif result['error'] == "Invalid credentials":
            return {"error": "Invalid credentials"}, 401

@app.route("/user/<int:user_id>/books", methods=["GET"])
def get_user_books(user_id):
    user = db.session.get(User, user_id)

    if not user:
        return {"error": "User not found"}, 404

    books = bookschema.dump(user.owned_books, many=True)

    return jsonify(books), 200