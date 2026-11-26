# London Travel Agent (Google ADK)

An AI agent built with Google's Agent Development Kit (ADK) that helps you work out the best way to get around London right now.

It uses two tools together:

- **Weather:** checks the real-time weather so the advice makes sense (walking, cycling or staying underground).
- **TfL journey planner:** pulls live data from the Transport for London API to plan public transport journeys between stations, postcodes or place names.

Ask it something like *"How do I get from Stratford to Canary Wharf?"* and it combines the weather with live TfL data to suggest the best option.

## How it works

- `my_agent/agent.py` holds the agent and its tools.
- `plan_journey(origin, destination)` calls the TfL journey planner. If a place name is ambiguous (e.g. "Stratford" also matches shops and streets), it looks up the station's exact TfL ID first, and if TfL still returns a list of options, the agent picks one and tries again.
- The agent decides when to call each tool and puts the results into one answer.

## Run it yourself

1. Clone the repo and open the folder.
2. Create and activate a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
3. Install ADK:
   ```bash
   pip install google-adk
   ```
4. Create a `.env` file inside `my_agent/` and add your API key (never commit this file):
   ```
   GOOGLE_API_KEY=your_key_here
   ```
5. From the project folder, start the agent:
   ```bash
   adk web
   ```
   Then open the link it prints and start chatting.

## Built with

- Python
- Google Agent Development Kit (ADK)
- TfL Unified API

## Author

Shankar Jora (Sonny), BSc Data Science and AI, University of East London
