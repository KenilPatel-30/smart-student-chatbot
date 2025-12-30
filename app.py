import os
from flask import Flask, render_template, redirect, url_for, request, flash, jsonify
from flask_login import LoginManager, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
import click

from models import db, User, Conversation, Message
from chat_engine import ChatEngine

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///db.sqlite'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

login_manager = LoginManager()
login_manager.login_view = 'login'
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# Initialize Chat Engine
bot = ChatEngine()

# Click commands
@app.cli.command("init-db")
def init_db_command():
    """Clear the existing data and create new tables."""
    with app.app_context():
        db.create_all()
    click.echo("Initialized the database.")

@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('chat'))
        
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if user and check_password_hash(user.password, password):
            login_user(user)
            # Redirect to the most recent conversation or create one
            last_conv = Conversation.query.filter_by(user_id=user.id).order_by(Conversation.created_at.desc()).first()
            if last_conv:
                return redirect(url_for('chat', conversation_id=last_conv.id))
            return redirect(url_for('new_chat'))
        else:
            flash('Invalid username or password')
            
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for('chat'))
        
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if user:
            flash('Username already exists')
            return redirect(url_for('signup'))
        
        new_user = User(username=username, password=generate_password_hash(password, method='scrypt'))
        db.session.add(new_user)
        db.session.commit()
        
        login_user(new_user)
        return redirect(url_for('new_chat'))
        
    return render_template('signup.html')

@app.route('/new_chat')
@login_required
def new_chat():
    conv = Conversation(user_id=current_user.id)
    db.session.add(conv)
    db.session.commit()
    return redirect(url_for('chat', conversation_id=conv.id))

@app.route('/chat')
@app.route('/chat/<int:conversation_id>')
@login_required
def chat(conversation_id=None):
    if conversation_id is None:
         # Redirect to the most recent conversation or create one
        last_conv = Conversation.query.filter_by(user_id=current_user.id).order_by(Conversation.created_at.desc()).first()
        if last_conv:
            return redirect(url_for('chat', conversation_id=last_conv.id))
        return redirect(url_for('new_chat'))
        
    conversation = db.session.get(Conversation, conversation_id)
    if not conversation:
        # If conversation doesn't exist (deleted or invalid ID), redirect to new chat
        return redirect(url_for('new_chat'))
        
    if conversation.user_id != current_user.id:
        flash('Unauthorized access')
        return redirect(url_for('new_chat'))
        
    messages = Message.query.filter_by(conversation_id=conversation_id).order_by(Message.created_at).all()
    conversations = Conversation.query.filter_by(user_id=current_user.id).order_by(Conversation.created_at.desc()).all()
    
    return render_template('chat.html', 
                         username=current_user.username,
                         conversation=conversation,
                         messages=messages,
                         conversations=conversations)

@app.route('/api/chat', methods=['POST'])
@login_required
def api_chat():
    data = request.json
    print(f"DEBUG: Received payload: {data}")
    user_message = data.get('message')
    conversation_id = data.get('conversation_id')
    
    if not user_message or not conversation_id:
        print("DEBUG: Missing message or conversation_id")
        return jsonify({'error': 'Missing data'}), 400
        
    # Verify ownership
    conversation = db.session.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403

    # Save User Message
    db.session.add(Message(conversation_id=conversation_id, role='user', content=user_message))
    db.session.commit()
    
    # Get History for context
    history_msgs = Message.query.filter_by(conversation_id=conversation_id).order_by(Message.created_at).all()
    # Convert to format expected by ChatEngine (optional, or just pass list)
    history = [{"role": m.role, "content": m.content} for m in history_msgs]
    
    bot_response = bot.chat(user_message, history=history)
    
    # Save Bot Message
    db.session.add(Message(conversation_id=conversation_id, role='bot', content=bot_response))
    
    # Auto-Name if it's the first exchange (or title is still default)
    if conversation.title == "New Chat":
        new_title = bot.generate_title(user_message, bot_response)
        conversation.title = new_title
        
    db.session.commit()
    
    return jsonify({'response': bot_response, 'title': conversation.title})

@app.route('/api/conversation/<int:conversation_id>/rename', methods=['POST'])
@login_required
def rename_conversation(conversation_id):
    data = request.json
    new_title = data.get('title')
    
    if not new_title:
        return jsonify({'error': 'Missing title'}), 400
        
    conversation = db.session.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
        
    conversation.title = new_title
    db.session.commit()
    
    return jsonify({'success': True, 'title': new_title})

@app.route('/api/conversation/<int:conversation_id>', methods=['DELETE'])
@login_required
def delete_conversation(conversation_id):
    conversation = db.session.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
        
    # Delete associated messages first (though cascade might handle it if set up, explicit is safer here without checking models)
    Message.query.filter_by(conversation_id=conversation_id).delete()
    db.session.delete(conversation)
    db.session.commit()
    
    return jsonify({'success': True})

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True)
