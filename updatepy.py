from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)
app.secret_key = "secret123"
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///bookstore.db'
# initialize SQLAlchemy with the Flask app
db = SQLAlchemy(app)

# --- Models --- #
class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    price = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(100), nullable=True)
    image = db.Column(db.String(200), nullable=True)

    def __repr__(self):
        return f"<Book {self.title}>"


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(200), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)

    def __repr__(self):
        return f"<User {self.email}>"


class Cart(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey('book.id'), nullable=False)

    user = db.relationship('User', backref=db.backref('cart_items', lazy=True))
    book = db.relationship('Book')

    def __repr__(self):
        return f"<Cart user={self.user_id} book={self.book_id}>"

# ---------------- ROUTES ---------------- #

@app.route('/')
def home():
    books = Book.query.filter_by(category='Home').all()
    return render_template('index.html', books=books)

@app.route('/newarrivals')
def new_arrivals():
    books = Book.query.filter_by(category='New Arrivals').all()
    return render_template('newarrivals.html', books=books)

@app.route('/manga')
def manga():
    books = Book.query.filter_by(category='Manga').all()
    return render_template('manga.html', books=books)

@app.route('/cart')
def cart():
    items_data = []
    # If user is logged in, load cart items from DB
    if 'user_id' in session:
        cart_items = Cart.query.filter_by(user_id=session['user_id']).all()
        for ci in cart_items:
            # assume quantity 1 per DB row; extend later if needed
            items_data.append({'book': ci.book, 'qty': 1})
    else:
        # load cart from session for anonymous users
        sess_cart = session.get('cart', [])
        for entry in sess_cart:
            book = Book.query.get(entry.get('book_id'))
            if book:
                items_data.append({'book': book, 'qty': entry.get('qty', 1)})
    # compute total
    total = sum((it['book'].price or 0) * (it.get('qty', 1) or 1) for it in items_data)
    return render_template('cart.html', items=items_data, total=total)

@app.route('/add_to_cart/<int:book_id>')
def add_to_cart(book_id):
    # Allow anonymous users to add to cart (store in session)
    if 'user_id' in session:
        cart_item = Cart(user_id=session['user_id'], book_id=book_id)
        db.session.add(cart_item)
        db.session.commit()
        return redirect(url_for('cart'))
    else:
        sess_cart = session.get('cart', [])
        # find existing entry
        found = False
        for entry in sess_cart:
            if entry.get('book_id') == book_id:
                entry['qty'] = entry.get('qty', 1) + 1
                found = True
                break
        if not found:
            sess_cart.append({'book_id': book_id, 'qty': 1})
        session['cart'] = sess_cart
        return redirect(url_for('cart'))


@app.route('/add_to_cart_by_title', methods=['POST', 'GET'])
def add_to_cart_by_title():
    title = request.values.get('title')
    if not title:
        return redirect(url_for('manga'))
    book = Book.query.filter_by(title=title).first()
    if not book:
        return redirect(url_for('manga'))
    # delegate to existing add_to_cart
    return add_to_cart(book.id)


@app.route('/update_cart/<int:book_id>', methods=['POST'])
def update_cart(book_id):
    try:
        qty = int(request.form.get('qty', 1))
    except (TypeError, ValueError):
        qty = 1

    if 'user_id' in session:
        user_id = session['user_id']
        # current count of rows for user/book
        current = Cart.query.filter_by(user_id=user_id, book_id=book_id).count()
        if qty <= 0:
            # remove all rows
            Cart.query.filter_by(user_id=user_id, book_id=book_id).delete()
            db.session.commit()
            return redirect(url_for('cart'))
        if qty > current:
            for _ in range(qty - current):
                db.session.add(Cart(user_id=user_id, book_id=book_id))
            db.session.commit()
            return redirect(url_for('cart'))
        if qty < current:
            # delete excess rows
            to_delete = Cart.query.filter_by(user_id=user_id, book_id=book_id).limit(current - qty).all()
            for d in to_delete:
                db.session.delete(d)
            db.session.commit()
            return redirect(url_for('cart'))
        return redirect(url_for('cart'))
    else:
        sess_cart = session.get('cart', [])
        updated = False
        for entry in sess_cart:
            if entry.get('book_id') == book_id:
                if qty <= 0:
                    sess_cart.remove(entry)
                else:
                    entry['qty'] = qty
                updated = True
                break
        if not updated and qty > 0:
            sess_cart.append({'book_id': book_id, 'qty': qty})
        session['cart'] = sess_cart
        return redirect(url_for('cart'))


@app.route('/remove_from_cart/<int:book_id>', methods=['POST'])
def remove_from_cart(book_id):
    if 'user_id' in session:
        user_id = session['user_id']
        Cart.query.filter_by(user_id=user_id, book_id=book_id).delete()
        db.session.commit()
        return redirect(url_for('cart'))
    else:
        sess_cart = session.get('cart', [])
        sess_cart = [e for e in sess_cart if e.get('book_id') != book_id]
        session['cart'] = sess_cart
        return redirect(url_for('cart'))


@app.route('/clear_cart', methods=['POST'])
def clear_cart():
    """Clear the current user's cart.

    - If the user is logged in: delete all Cart rows for that user.
    - Otherwise: clear the session cart list.
    """
    if 'user_id' in session:
        user_id = session['user_id']
        Cart.query.filter_by(user_id=user_id).delete()
        db.session.commit()
    else:
        session['cart'] = []
    return redirect(url_for('cart'))

# ----------- USER AUTH ----------- #

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password, password):
            session['user_id'] = user.id
            return redirect(url_for('home'))
        else:
            return render_template('login.html', error="Invalid email or password")
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        hashed_pw = generate_password_hash(password)
        new_user = User(email=email, password=hashed_pw)
        db.session.add(new_user)
        db.session.commit()
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/logout')
def logout():
    session.pop('user_id', None)
    return redirect(url_for('home'))

# ----------- INIT DATABASE ----------- #

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        # Add example books once
        # Ensure sample books exist (add any missing by title)
        sample_titles = {
            # Home / Featured
            "Programming Languages": (9995.00, "Home", "programming languages.jpg"),
            "General Psychology by Aparna Raghvan": (9995.00, "Home", "general pyschology.jpg"),
            "Community Health Nursing": (9995.00, "Home", "community health nursing.jpg"),
            "Principles of Marketing": (9995.00, "Home", "principles of marketing.jpg"),
            "Knowledge Management": (9995.00, "Home", "knowledge management.jpg"),
            # New Arrivals
            "The Midnight Library": (799.00, "New Arrivals", "midnight.jpg"),
            "Fourth Wing": (899.00, "New Arrivals", "fourthwing.jpeg"),
            "The Housemaid": (750.00, "New Arrivals", "housemaid.jpg"),
            "Iron Flame": (999.00, "New Arrivals", "ironflame.jpg"),
            # Manga / others
            "Naruto Vol. 1": (499.00, "Manga", "naruto.jpg"),
            "Solo Leveling": (799.00, "Manga", "solo leveling.jpg"),
            "Attack on Titan": (799.00, "Manga", "Attack_on_Titan.webp"),
            "Neon Genisis Evangelion": (799.00, "Manga", "neon genisis evangelion.jpg")
        }
        # Add missing or update existing book image filenames to match static files
        for title, (price, category, image) in sample_titles.items():
            book = Book.query.filter_by(title=title).first()
            if not book:
                db.session.add(Book(title=title, price=price, category=category, image=image))
            else:
                # update category/price/image if different
                updated = False
                if book.category != category:
                    book.category = category
                    updated = True
                if book.price != price:
                    book.price = price
                    updated = True
                if book.image != image:
                    book.image = image
                    updated = True
                if updated:
                    db.session.add(book)
        db.session.commit()
    app.run(debug=True)
