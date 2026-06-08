from dotenv import load_dotenv
load_dotenv()
import os
print(os.getenv('GEMINI_API_KEY') or '<EMPTY>')
try:
    import google.genai
    print('GENAI_OK')
except Exception as e:
    print('GENAI_ERR', e)
