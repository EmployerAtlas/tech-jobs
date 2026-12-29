#!/usr/bin/env python3
"""Write invented job ads to try the board:  python3 make_sample.py sample.jsonl"""
import datetime as dt
import json
import sys

today = dt.date.today()
ADS = [("Platform Engineer", "Example Cloud", "Berlin", "Germany", "Kubernetes, Terraform, Golang and AWS", "Hybrid"),
       ("AI Engineer", "Sample Labs", "London", "United Kingdom", "Python, LangChain, LangGraph and PostgreSQL", "Remote OK"),
       ("Frontend Developer", "Demo Studio", "Paris", "France", "TypeScript, React.js and Next.js", "On-site"),
       ("Data Engineer", "Test Data Inc", "Toronto", "Canada", "Python, Apache Spark, Apache Kafka and dbt", "Hybrid"),
       ("Senior .NET Engineer", "Placeholder Bank", "Zurich", "Switzerland", "C#, .NET, SQL Server and Azure", "On-site")]
with open(sys.argv[1], "w") as out:
    for i, (title, org, city, country, skills, where) in enumerate(ADS, 1):
        out.write(json.dumps({
            "id": i, "title": title, "organization": org, "url": f"https://example.com/jobs/{i}",
            "date_posted": (today - dt.timedelta(days=i)).isoformat(), "last_seen_at": today.isoformat(),
            "connector_text_ok": True, "cities_derived": [city], "countries_derived": [country],
            "ai_work_arrangement": where, "ai_employment_type": ["FULL_TIME"],
            "description_text": f"This is an invented ad. {org} is looking for a {title} in {city}.\n\nYou work with {skills}. " + "You design, build and run our services together with a small team. " * 5}) + "\n")
