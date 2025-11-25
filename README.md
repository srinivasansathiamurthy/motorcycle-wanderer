Location Analyzer (Web App)

This project uses a Flask (Python) backend and an HTML/JS frontend to find and visualize points of interest.

1. Get Your API Keys

- SerpAPI Key (Required)

Sign up at https://serpapi.com
Get your API key from the dashboard
Used for: geocoding, places search (cafes, restaurants, museums, etc.)

- OpenWeatherMap API Key (Required)

Sign up for free at https://openweathermap.org/api
Get your API key from the dashboard
Used for: weather forecasts at lattice points
Note: Without this, the app will try weather.gov (US only) as fallback

Setup Instructions

Create a .env file in the same directory as location_analyzer_backend.py
Add your API keys to the .env file:

SERPAPI_API_KEY=your_serpapi_key_here
OPENWEATHER_API_KEY=your_openweather_key_here

Save and close the file.

2. Setup (Using uv)

This guide uses uv, a fast Python package installer. If you don't have it, you can install it first.

# On macOS / Linux
curl -LsSf [https://astral.sh/uv/install.sh](https://astral.sh/uv/install.sh) | sh

# On Windows (PowerShell)
irm [https://astral.sh/uv/install.ps1](https://astral.sh/uv/install.ps1) | iex


Setup Steps:

Create a virtual environment:

uv venv


This creates a .venv folder in your project directory.

Activate the environment:

# On macOS / Linux
source .venv/bin/activate

# On Windows (Command Prompt)
.venv\Scripts\activate


You'll know it's active because your shell prompt will change to show (.venv).

Install dependencies:
uv will use the requirements.txt file to install all the necessary packages.

uv pip install -r requirements.txt


3. How to Run the Application

You must run the backend server first, and then open the HTML file.

Step 1: Run the Backend Server

In your terminal (with the virtual environment activated):

python location_analyzer_backend.py


You should see output like:

SerpApi key found. Starting Flask server at [http://127.0.0.1:5000](http://127.0.0.1:5000)
 * Running on [http://127.0.0.1:5000](http://127.0.0.1:5000)
...


Leave this terminal running. It is now your server.

Step 2: Open the Frontend

In your file explorer, find and double-click the map_visualizer.html file to open it in your web browser (like Chrome or Firefox).

The page will load, and you'll see the first prompt. The application is now fully functional and will make live API calls to your local Python server.