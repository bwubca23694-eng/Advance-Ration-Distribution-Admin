from flask import Flask, render_template, request, redirect, jsonify, flash, url_for
from pymongo import MongoClient
from datetime import datetime
import os

app = Flask(__name__, template_folder="templates")
app.secret_key = "heis_secret_key_2024"  # Required for flash messages

# -------- MongoDB --------
try:
    client = MongoClient("mongodb+srv://1millionornothing555_db_user:2580@advancerationdistributi.jzvb5sa.mongodb.net/?appName=AdvanceRationDistribution", serverSelectionTimeoutMS=5000)
    client.server_info()  # Test connection
    db = client["heis_db"]
    ration_col = db["ration_policies"]
    households_col = db["households"]
    persons_col = db["persons"]
except Exception as e:
    print(f"MongoDB connection failed: {e}")
    exit(1)

# -------- DASHBOARD --------
@app.route("/")
def dashboard():
    """Main admin dashboard with statistics"""
    try:
        # Get statistics
        total_households = households_col.count_documents({})
        total_persons = persons_col.count_documents({})
        served_households = households_col.count_documents({"served": True})
        pending_households = total_households - served_households
        
        # Get current month policy
        current_month = datetime.now().strftime("%B")
        current_policy = ration_col.find_one({"month": current_month})
        
        # Get recent registrations
        recent_persons = list(persons_col.find().sort("registered_at", -1).limit(5))
        
        stats = {
            "total_households": total_households,
            "total_persons": total_persons,
            "served_households": served_households,
            "pending_households": pending_households,
            "current_month": current_month,
            "current_policy": current_policy,
            "recent_persons": recent_persons,
            "serve_percentage": round((served_households / total_households * 100) if total_households > 0 else 0, 1)
        }
        
        return render_template("dashboard.html", stats=stats)
    except Exception as e:
        flash(f"Error loading dashboard: {str(e)}", "danger")
        return render_template("dashboard.html", stats=None)

# -------- RATION CONFIGURATION --------
@app.route("/ration-config", methods=["GET", "POST"])
def ration_config():
    """Configure monthly ration policies"""
    if request.method == "POST":
        try:
            month = request.form.get("month")

            if not month:
                flash("Please select a month", "warning")
                return redirect(url_for("ration_config"))

            item_names = request.form.getlist("item_name[]")
            item_types = request.form.getlist("item_type[]")
            quantities = request.form.getlist("quantity[]")
            units = request.form.getlist("unit[]")

            # Validate items
            if not item_names or not all(item_names):
                flash("Please provide at least one item with valid data", "warning")
                return redirect(url_for("ration_config"))

            items_list = []
            for i in range(len(item_names)):
                if item_names[i].strip():  # Skip empty items
                    items_list.append({
                        "name": item_names[i].strip(),
                        "type": item_types[i],
                        "quantity": float(quantities[i]),
                        "unit": units[i]
                    })

            # Update or create policy
            ration_col.update_one(
                {"month": month},
                {
                    "$set": {
                        "month": month,
                        "items": items_list,
                        "updated_at": datetime.utcnow()
                    }
                },
                upsert=True
            )

            flash(f"Ration policy for {month} saved successfully!", "success")
            return redirect(url_for("ration_config"))

        except Exception as e:
            flash(f"Error saving policy: {str(e)}", "danger")
            return redirect(url_for("ration_config"))

    # GET request - show form and existing policies
    policies = list(ration_col.find().sort("updated_at", -1))
    return render_template("ration_config.html", policies=policies)

# -------- DELETE POLICY --------
@app.route("/delete-policy/<month>", methods=["POST"])
def delete_policy(month):
    """Delete a ration policy"""
    try:
        result = ration_col.delete_one({"month": month})
        if result.deleted_count > 0:
            flash(f"Policy for {month} deleted successfully!", "success")
        else:
            flash(f"Policy for {month} not found", "warning")
    except Exception as e:
        flash(f"Error deleting policy: {str(e)}", "danger")
    
    return redirect(url_for("ration_config"))

# -------- MONTHLY RESET --------
@app.route("/monthly-reset", methods=["GET", "POST"])
def monthly_reset():
    """Reset served status for new month"""
    if request.method == "POST":
        try:
            confirm = request.form.get("confirm")
            
            if confirm != "RESET":
                flash("Please type 'RESET' to confirm", "warning")
                return redirect(url_for("monthly_reset"))
            
            # Reset all households
            result = households_col.update_many(
                {},
                {
                    "$set": {
                        "served": False,
                        "last_reset": datetime.utcnow()
                    },
                    "$unset": {
                        "served_date": "",
                        "served_month": ""
                    }
                }
            )
            
            flash(f"Successfully reset {result.modified_count} households for new month!", "success")
            return redirect(url_for("dashboard"))
            
        except Exception as e:
            flash(f"Error resetting households: {str(e)}", "danger")
            return redirect(url_for("monthly_reset"))
    
    # GET request - show confirmation page
    served_count = households_col.count_documents({"served": True})
    total_count = households_col.count_documents({})
    
    return render_template(
        "monthly_reset.html",
        served_count=served_count,
        total_count=total_count
    )

# -------- VIEW HOUSEHOLDS --------
@app.route("/households")
def view_households():
    """View all households with members"""
    try:
        # Get filter parameters
        filter_served = request.args.get("served")
        search_query = request.args.get("search", "").strip()
        
        # Build query
        query = {}
        if filter_served == "true":
            query["served"] = True
        elif filter_served == "false":
            query["served"] = False
        
        if search_query:
            query["$or"] = [
                {"household_id": {"$regex": search_query, "$options": "i"}},
                {"head.name": {"$regex": search_query, "$options": "i"}},
                {"head.aadhaar": {"$regex": search_query, "$options": "i"}}
            ]
        
        households = list(households_col.find(query).sort("created_at", -1))
        
        # Enrich with member details
        for h in households:
            member_ids = h.get("members", [])
            h["member_details"] = list(persons_col.find({"_id": {"$in": member_ids}}))
        
        return render_template(
            "households.html",
            households=households,
            filter_served=filter_served,
            search_query=search_query
        )
        
    except Exception as e:
        flash(f"Error loading households: {str(e)}", "danger")
        return render_template("households.html", households=[])

# -------- VIEW PERSONS --------
@app.route("/persons")
def view_persons():
    """View all registered persons"""
    try:
        search_query = request.args.get("search", "").strip()
        
        query = {}
        if search_query:
            query["$or"] = [
                {"name": {"$regex": search_query, "$options": "i"}},
                {"aadhaar": {"$regex": search_query, "$options": "i"}},
                {"household_id": {"$regex": search_query, "$options": "i"}}
            ]
        
        persons = list(persons_col.find(query).sort("registered_at", -1))
        
        return render_template(
            "persons.html",
            persons=persons,
            search_query=search_query
        )
        
    except Exception as e:
        flash(f"Error loading persons: {str(e)}", "danger")
        return render_template("persons.html", persons=[])

# -------- API ENDPOINTS --------
@app.route("/api/stats")
def api_stats():
    """Get statistics as JSON"""
    try:
        stats = {
            "total_households": households_col.count_documents({}),
            "total_persons": persons_col.count_documents({}),
            "served_households": households_col.count_documents({"served": True}),
            "current_month": datetime.now().strftime("%B")
        }
        return jsonify(stats)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# -------- ERROR HANDLERS --------
@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", error="Page not found"), 404

@app.errorhandler(500)
def server_error(e):
    return render_template("error.html", error="Internal server error"), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
