import sys
import json
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))


# pyrefly: ignore [missing-import]
from graph import app

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

def load_users():
    with open(os.path.join(DATA_DIR, "users.json"), "r") as f:
        return json.load(f)

def run_query(username: str, query: str):
    users = load_users()
    if username not in users:
        print(f"Error: User '{username}' not found.")
        return
        
    user_info = users[username]
    role = user_info["role"]
    name = user_info["name"]
    department = user_info["department"]
    
    print(f"\n{'='*50}")
    print(f"User: {name} | Dept: {department} | Role: {role}")
    print(f"Query: \"{query}\"")
    print(f"{'-'*50}")
    
    # Run through LangGraph pipeline
    result = app.invoke({
        "question": query,
        "user_role": role
    })
    
    print("\n[AI Assistant Response]")
    print(result["answer"])
    print(f"{'='*50}\n")

if __name__ == "__main__":
    print("Welcome to Enterprise RAG Intelligence Challenge")
    print("Data Sources: HR Policies (Text), Financials (CSV), Server Logs (JSON)")
    
    # Test 1: HR user asking about general policies (Allowed)
    run_query("alice", "What is the PTO policy?")
    
    # Test 2: HR user asking about finance (Denied)
    run_query("alice", "What were the sales department profits in Q3?")
    
    # Test 3: Finance user asking about finance (Allowed)
    run_query("bob", "What were the sales department profits in Q3?")
    
    # Test 4: Engineering user asking about server issues (Allowed)
    run_query("charlie", "Did any users successfully log in today, and were there any database issues?")
    
    # Test 5: Executive asking about multiple things (Exec has access to HR and Finance, let's see)
    run_query("diana", "Are there any ad spend expenses for marketing, and what is the reimbursement policy?")
