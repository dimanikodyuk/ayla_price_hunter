import threading,logging,os
from pathlib import Path
from dotenv import load_dotenv
from flask import Flask
from core.database import db,initialize
from services import scanner,localization
from web.routes import register
load_dotenv()
logging.basicConfig(level=logging.INFO)
def create_app():
 initialize()
 app=Flask(__name__,template_folder='web/templates',static_folder='web/static')
 app.add_template_filter(localization.display,'uk_name')
 register(app,db,scanner.lock,localization)
 from services.performance import install
 install(app,db)
 return app
if __name__=='__main__':
 app=create_app()
 threading.Thread(target=scanner.worker,daemon=True).start()
 app.run(host=os.getenv('HOST','0.0.0.0'),port=int(os.getenv('PORT','8097')),debug=False)
