import json
import os
import math
import time
import requests
from datetime import datetime
from typing import TypedDict, List, Tuple, Optional
from serpapi import GoogleSearch
from dotenv import load_dotenv
from flask import Flask, request, jsonify
from flask_cors import CORS
from concurrent.futures import ThreadPoolExecutor, as_completed

# --- Configuration ---
load_dotenv()

# --- Flask App Setup ---
app = Flask(__name__)
# Allow requests from the HTML file (which might be opened as file://)
CORS(app)

# --- Type Definition ---
class LocationAnalysisState(TypedDict):
    location_1_name: str
    location_2_name: str
    lattice_density: Optional[int]
    k_days: Optional[int]
    user_confirmation: Optional[bool]
    location_1_coords: Optional[Tuple[float, float]]
    location_2_coords: Optional[Tuple[float, float]]
    distance_miles: Optional[float]
    circle_midpoint: Optional[Tuple[float, float]]
    circle_radius_miles: Optional[float]
    lattice_points: Optional[List[Tuple[float, float]]]
    all_fetched_data: List[dict]
    current_task_description: str
    error_message: Optional[str]
    weather_by_point: Optional[dict]  # Store weather forecast for each lattice point

# --- Helper Functions ---

def get_serpapi_key():
    key = os.environ.get("SERPAPI_API_KEY")
    if not key:
        print("Warning: SERPAPI_API_KEY not set. API calls will fail.")
    return key

def haversine(coord1, coord2):
    """Calculate distance in MILES between two coordinates"""
    R = 3959  # Earth radius in MILES (changed from 6371 km)
    lat1, lon1 = math.radians(coord1[0]), math.radians(coord1[1])
    lat2, lon2 = math.radians(coord2[0]), math.radians(coord2[1])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = math.sin(dlat / 2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    distance = R * c
    return distance  # in miles

def get_geocoordinates(location_name: str) -> Optional[Tuple[float, float]]:
    print(f"Geocoding: {location_name}")
    try:
        params = {
            "api_key": get_serpapi_key(),
            "engine": "google_maps",
            "q": location_name,
            "type": "search"
        }
        search = GoogleSearch(params)
        results = search.get_dict()
        
        place = results.get("place_results", {})
        if "gps_coordinates" in place:
            coords = place["gps_coordinates"]
            return (coords["latitude"], coords["longitude"])
        elif "search_information" in results and "local_results_map" in results["search_information"]:
             coords = results["search_information"]["local_results_map"]["gps_coordinates"]
             return (coords["latitude"], coords["longitude"])
        print(f"Warning: Could not geocode {location_name}")
        return None
    except Exception as e:
        print(f"Error geocoding {location_name}: {e}")
        return None

def get_travel_time_osm(coord1: Tuple[float, float], coord2: Tuple[float, float]) -> dict:
    """Get travel time and distance using OpenStreetMap's OSRM routing service"""
    try:
        # Using OSRM public demo server (for production, consider hosting your own)
        url = f"http://router.project-osrm.org/route/v1/driving/{coord1[1]},{coord1[0]};{coord2[1]},{coord2[0]}"
        params = {
            "overview": "false",
            "geometries": "geojson",
            "steps": "false"
        }
        
        response = requests.get(url, params=params, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data["routes"]:
                route = data["routes"][0]
                distance_meters = route["distance"]
                duration_seconds = route["duration"]
                
                return {
                    "distance_miles": distance_meters * 0.000621371,  # Convert meters to miles
                    "duration_minutes": duration_seconds / 60,
                    "duration_formatted": f"{int(duration_seconds // 3600)}h {int((duration_seconds % 3600) // 60)}m" if duration_seconds >= 3600 else f"{int(duration_seconds // 60)}m"
                }
        
        # Fallback to haversine if OSRM fails
        return {
            "distance_miles": haversine(coord1, coord2),
            "duration_minutes": haversine(coord1, coord2) * 2,  # Rough estimate: 30mph average
            "duration_formatted": "Estimate",
            "is_estimate": True
        }
    except Exception as e:
        print(f"Error getting travel time: {e}")
        return {
            "distance_miles": haversine(coord1, coord2),
            "duration_minutes": haversine(coord1, coord2) * 2,
            "duration_formatted": "Estimate",
            "is_estimate": True
        }

# --- Logic Functions (from graph nodes) ---

def geocode_locations(state: LocationAnalysisState) -> LocationAnalysisState:
    print("--- Step 1a: geocode_locations ---")
    name1 = state["location_1_name"]
    name2 = state["location_2_name"]
    coords1 = get_geocoordinates(name1)
    coords2 = get_geocoordinates(name2)
    
    if not coords1 or not coords2:
        return {**state, "error_message": "Failed to geocode one or both locations."}
    return {**state, "location_1_coords": coords1, "location_2_coords": coords2, "error_message": None}

def calculate_circle_and_distance(state: LocationAnalysisState) -> LocationAnalysisState:
    print("--- Step 1b: calculate_circle_and_distance ---")
    coords1 = state["location_1_coords"]
    coords2 = state["location_2_coords"]
    
    if not coords1 or not coords2:
         return {**state, "error_message": "Missing coordinates, cannot calculate circle."}
    dist_miles = haversine(coords1, coords2)
    radius_miles = dist_miles / 2
    mid_lat = (coords1[0] + coords2[0]) / 2
    mid_lon = (coords1[1] + coords2[1]) / 2
    midpoint = (mid_lat, mid_lon)
    
    print(f"Distance: {dist_miles:.2f} miles")
    
    return {
        **state,
        "distance_miles": dist_miles,
        "circle_midpoint": midpoint,
        "circle_radius_miles": radius_miles,
        "current_task_description": f"Distance is {dist_miles:.2f} miles. Ready to generate lattice."
    }

def generate_lattice(state: LocationAnalysisState) -> LocationAnalysisState:
    print("--- Step 2: generate_lattice ---")
    density = state.get("lattice_density")
    midpoint = state.get("circle_midpoint")
    radius_miles = state.get("circle_radius_miles")

    if not all([density, midpoint, radius_miles]):
        return {**state, "error_message": "Missing density, midpoint, or radius."}
    
    # Ensure density is an integer
    try:
        density = int(density)
        if density < 2:
             density = 2 # Minimum 2x2 grid
    except Exception:
        return {**state, "error_message": "Lattice density must be a number."}

    lat_mid, lon_mid = midpoint
    # Convert miles to degrees (rough approximation: 1 degree latitude ≈ 69 miles)
    radius_deg = radius_miles / 69.0 
    points = []
    step = (radius_deg * 2) / (density - 1) if density > 1 else 0

    for i in range(density):
        lat = (lat_mid - radius_deg) + i * step
        for j in range(density):
            lon = (lon_mid - radius_deg) + j * step
            # IMPORTANT: Only include points that are within the circle
            if haversine(midpoint, (lat, lon)) <= radius_miles:
                points.append((lat, lon))

    print(f"Generated {len(points)} lattice points within the circle.")
    
    return {
        **state,
        "lattice_points": points,
        "current_task_description": f"Generated {len(points)} lattice points for {density}x{density} grid. OK?"
    }

def fetch_weather_for_point(point: Tuple[float, float], k_days: int) -> dict:
    """Fetch weather forecast for a specific point using OpenWeatherMap API"""
    lat, lon = point
    weather_data = {}
    
    # Try OpenWeatherMap API first
    openweather_key = os.environ.get("OPENWEATHER_API_KEY")
    if openweather_key:
        try:
            # Get current weather and forecast
            url = f"https://api.openweathermap.org/data/2.5/forecast"
            params = {
                "lat": lat,
                "lon": lon,
                "appid": openweather_key,
                "units": "imperial",  # Use Fahrenheit
                "cnt": min(k_days * 8, 40)  # 8 forecasts per day (3-hour intervals), max 40
            }
            
            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                
                # Get current conditions from first item
                if data.get("list") and len(data["list"]) > 0:
                    current = data["list"][0]
                    weather_data["current"] = {
                        "temperature": f"{round(current['main']['temp'])}°F",
                        "conditions": current['weather'][0]['description'].title() if current.get('weather') else "N/A",
                        "humidity": f"{current['main']['humidity']}%",
                        "wind": f"{round(current['wind']['speed'])} mph",
                        "precipitation": f"{current.get('pop', 0) * 100:.0f}%",
                        "feels_like": f"{round(current['main']['feels_like'])}°F"
                    }
                    
                    # Group forecasts by day
                    from datetime import datetime
                    daily_forecasts = {}
                    
                    for item in data["list"]:
                        date = datetime.fromtimestamp(item["dt"]).strftime("%A")
                        
                        if date not in daily_forecasts:
                            daily_forecasts[date] = {
                                "temps": [],
                                "conditions": [],
                                "precipitation": []
                            }
                        
                        daily_forecasts[date]["temps"].append(item["main"]["temp"])
                        if item.get("weather"):
                            daily_forecasts[date]["conditions"].append(item["weather"][0]["description"])
                        daily_forecasts[date]["precipitation"].append(item.get("pop", 0))
                    
                    # Create daily summary
                    weather_data["forecast"] = []
                    for day, data_points in list(daily_forecasts.items())[:k_days]:
                        # Get most common weather condition
                        conditions = data_points["conditions"]
                        most_common = max(set(conditions), key=conditions.count) if conditions else "N/A"
                        
                        # Calculate precipitation chance
                        max_precip = max(data_points["precipitation"]) if data_points["precipitation"] else 0
                        precip_str = "Clear"
                        if max_precip > 0.7:
                            precip_str = f"{max_precip * 100:.0f}% rain"
                        elif max_precip > 0.3:
                            precip_str = f"{max_precip * 100:.0f}% chance"
                        
                        weather_data["forecast"].append({
                            "day": day,
                            "weather": most_common.title(),
                            "temperature_high": f"{round(max(data_points['temps']))}°F",
                            "temperature_low": f"{round(min(data_points['temps']))}°F",
                            "precipitation": precip_str
                        })
                    
                print(f"Successfully fetched weather from OpenWeatherMap for ({lat:.4f}, {lon:.4f})")
                return weather_data
                
        except Exception as e:
            print(f"Error with OpenWeatherMap: {e}")
    
    # Fallback to weather.gov API (US only)
    try:
        # First get the grid point
        point_url = f"https://api.weather.gov/points/{lat},{lon}"
        headers = {"User-Agent": "LocationAnalyzer/1.0"}
        response = requests.get(point_url, headers=headers, timeout=5)
        
        if response.status_code == 200:
            point_data = response.json()
            forecast_url = point_data["properties"]["forecast"]
            
            # Get forecast
            forecast_response = requests.get(forecast_url, headers=headers, timeout=5)
            if forecast_response.status_code == 200:
                forecast_data = forecast_response.json()
                periods = forecast_data["properties"]["periods"]
                
                # Current conditions (first period)
                if periods:
                    current_period = periods[0]
                    weather_data["current"] = {
                        "temperature": f"{current_period['temperature']}°{current_period['temperatureUnit']}",
                        "conditions": current_period["shortForecast"],
                        "humidity": "N/A",
                        "wind": current_period["windSpeed"],
                        "precipitation": "N/A",
                        "feels_like": f"{current_period['temperature']}°{current_period['temperatureUnit']}"
                    }
                    
                    # Forecast
                    weather_data["forecast"] = []
                    for i in range(0, min(len(periods), k_days * 2), 2):  # Skip every other (day/night pairs)
                        if i < len(periods):
                            day_period = periods[i]
                            night_period = periods[i + 1] if i + 1 < len(periods) else day_period
                            
                            weather_data["forecast"].append({
                                "day": day_period["name"],
                                "weather": day_period["shortForecast"],
                                "temperature_high": f"{day_period['temperature']}°{day_period['temperatureUnit']}",
                                "temperature_low": f"{night_period['temperature']}°{night_period['temperatureUnit']}",
                                "precipitation": day_period.get("probabilityOfPrecipitation", {}).get("value", "N/A")
                            })
                    
                print(f"Successfully fetched weather from weather.gov for ({lat:.4f}, {lon:.4f})")
                return weather_data
                
    except Exception as e:
        print(f"Error with weather.gov: {e}")
    
    # If all else fails, return error
    weather_data["error"] = "Unable to fetch weather data"
    print(f"Failed to fetch weather for ({lat:.4f}, {lon:.4f})")
    return weather_data

def fetch_data_for_point(point: Tuple[float, float], k_days: int, midpoint: Tuple[float, float], radius_miles: float) -> List[dict]:
    """Fetch data for a point, but only return items within the circle"""
    lat, lon = point
    ll_str = f"@{lat},{lon},15z"
    results = []
    print(f"Fetching data for point: ({lat:.4f}, {lon:.4f})")
    
    queries = {
        "cafes": "cafe",
        "museums": "museum",
        "restaurants": "restaurant",
        "sightseeing": "artisan shops or arcades or cultural center",
        "gas_stations": "gas station",
        "hotels": "hotel",
    }
    
    for data_type, query in queries.items():
        try:
            params = {
                "api_key": get_serpapi_key(),
                "engine": "google_maps",
                "q": query,
                "ll": ll_str,
                "type": "search",
                "hl": "en"
            }
            search = GoogleSearch(params)
            res = search.get_dict()
            
            for item in res.get("local_results", []):
                # Check if item has coordinates and is within the circle
                if "gps_coordinates" in item:
                    item_coords = (item["gps_coordinates"]["latitude"], item["gps_coordinates"]["longitude"])
                    distance = haversine(midpoint, item_coords)
                    if distance <= radius_miles:  # Only include if within circle
                        item["data_type"] = data_type
                        item["source_point"] = point
                        item["distance_from_center_miles"] = distance
                        results.append(item)
                    else:
                        print(f"  Skipping {item.get('title', 'unknown')} - outside circle ({distance:.2f} miles)")
        except Exception as e:
            print(f"Error fetching {data_type} for {point}: {e}")
    
    return results

def parallel_data_fetch(state: LocationAnalysisState) -> LocationAnalysisState:
    print("--- Step 3: parallel_data_fetch ---")
    points = state.get("lattice_points")
    k_days = state.get("k_days")
    midpoint = state.get("circle_midpoint")
    radius_miles = state.get("circle_radius_miles")
    
    if not k_days:
        k_days = 1
    try:
        k_days = int(k_days)
    except Exception:
        k_days = 1
        
    if not points:
        return {**state, "error_message": "Missing lattice points for data fetch."}

    print(f"Starting parallel fetch for {len(points)} points. This may take a while...")
    print(f"Estimated API calls: {len(points) * 7}")  # Updated: 6 place types + 1 weather
    
    all_data = []
    weather_by_point = {}
    
    # Use ThreadPoolExecutor for parallel fetching of place data
    with ThreadPoolExecutor(max_workers=5) as executor:
        # Submit all data fetch tasks (places)
        data_futures = {
            executor.submit(fetch_data_for_point, point, k_days, midpoint, radius_miles): point 
            for point in points
        }
        
        # Collect data results
        for future in as_completed(data_futures):
            try:
                result = future.result()
                all_data.extend(result)
            except Exception as e:
                print(f"Error in data fetch: {e}")
    
    # Fetch weather data sequentially with delay to avoid rate limiting
    import time
    print(f"Fetching weather for {len(points)} points (with 0.5s delay between calls)...")
    for i, point in enumerate(points):
        try:
            print(f"Fetching weather {i+1}/{len(points)}...")
            weather_data = fetch_weather_for_point(point, k_days)
            weather_by_point[f"{point[0]},{point[1]}"] = weather_data
            
            # Add delay between weather API calls (except after the last one)
            if i < len(points) - 1:
                time.sleep(0.5)
                
        except Exception as e:
            print(f"Error fetching weather for point {i+1}: {e}")
            weather_by_point[f"{point[0]},{point[1]}"] = {"error": str(e)}

    print(f"Fetched a total of {len(all_data)} data items within the circle.")
    
    return {
        **state,
        "all_fetched_data": all_data,
        "weather_by_point": weather_by_point,
        "current_task_description": "Data fetch complete."
    }

# --- API Endpoints ---

@app.route("/api/step1-geocode", methods=["POST"])
def api_step1():
    """Geocodes two locations and returns circle info."""
    data = request.json
    state = LocationAnalysisState(
        location_1_name=data.get("loc1_name"),
        location_2_name=data.get("loc2_name"),
        all_fetched_data=[],
        # Fill in other keys with None or default values
        lattice_density=None, k_days=None, user_confirmation=None,
        location_1_coords=None, location_2_coords=None, distance_miles=None,
        circle_midpoint=None, circle_radius_miles=None, lattice_points=None,
        current_task_description="", error_message=None, weather_by_point=None
    )
    
    state = geocode_locations(state)
    if state.get("error_message"):
        return jsonify(state), 400
        
    state = calculate_circle_and_distance(state)
    return jsonify(state)

@app.route("/api/step2-lattice", methods=["POST"])
def api_step2():
    """Generates lattice points based on user params."""
    data = request.json
    state = data.get("state")
    
    state["lattice_density"] = data.get("lattice_density")
    state["k_days"] = data.get("k_days")
    
    state = generate_lattice(state)
    if state.get("error_message"):
        return jsonify(state), 400

    return jsonify(state)

@app.route("/api/step3-fetch", methods=["POST"])
def api_step3():
    """Fetches all data for the given lattice points."""
    data = request.json
    state = data.get("state")
    
    state = parallel_data_fetch(state)
    if state.get("error_message"):
        return jsonify(state), 400
        
    return jsonify(state)

@app.route("/api/travel-time", methods=["POST"])
def api_travel_time():
    """Calculate travel time between two coordinates using OpenStreetMap"""
    data = request.json
    from_coords = data.get("from")
    to_coords = data.get("to")
    
    if not from_coords or not to_coords:
        return jsonify({"error": "Missing coordinates"}), 400
    
    result = get_travel_time_osm(
        (from_coords[0], from_coords[1]),
        (to_coords[0], to_coords[1])
    )
    
    return jsonify(result)

# --- Main execution ---
if __name__ == "__main__":
    if not os.environ.get("SERPAPI_API_KEY"):
        print("="*50)
        print("ERROR: SERPAPI_API_KEY environment variable not set.")
        print("Please set your API key in a .env file to run this server.")
        print("="*50)
    else:
        print("SerpApi key found. Starting Flask server at http://127.0.0.1:5000")
        
    if not os.environ.get("OPENWEATHER_API_KEY"):
        print("="*50)
        print("WARNING: OPENWEATHER_API_KEY not set.")
        print("Weather will try to use weather.gov (US only) as fallback.")
        print("For best results worldwide, get a free API key from:")
        print("https://openweathermap.org/api")
        print("Then add to .env: OPENWEATHER_API_KEY=your_key_here")
        print("="*50)
    else:
        print("OpenWeatherMap API key found for weather data.")
        
    if os.environ.get("SERPAPI_API_KEY"):
        app.run(debug=True, port=5000)