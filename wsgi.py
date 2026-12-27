from app import app, socketio
from config import HOST, PORT

if __name__ == "__main__":
    socketio.run(app, host=HOST, port=PORT, debug=False, allow_unsafe_werkzeug=True)
