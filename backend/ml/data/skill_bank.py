"""Per-role skill/employer/bullet vocabulary used by build_synthetic_data.py.

Every role defines a pool of skills larger than any one candidate actually
has. A candidate's true skill set is always a *subset* of `all_skills`; the
remainder is what lets the generator manufacture requirements the candidate
genuinely does not evidence (the unsupported-requirement training signal).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Role:
    name: str
    all_skills: list[str]
    core_skills: list[str]  # near-guaranteed to be in any candidate's true set
    responsibilities: list[str]
    employers: list[str]
    titles: list[str]
    bullet_templates: list[str]  # "{skill}" and "{metric}" placeholders
    metrics: list[str]
    degrees: list[str]


ROLES: list[Role] = [
    Role(
        name="AI Engineer",
        all_skills=[
            "Python", "PyTorch", "TensorFlow", "LangChain", "RAG", "vector databases",
            "FAISS", "Pinecone", "LLM fine-tuning", "prompt engineering", "FastAPI",
            "Docker", "Kubernetes", "AWS", "Azure", "GCP", "CI/CD", "REST APIs",
            "Hugging Face Transformers", "OpenAI API", "distributed training",
        ],
        core_skills=["Python", "PyTorch", "FastAPI", "REST APIs"],
        responsibilities=[
            "design and ship LLM-powered features end to end",
            "build retrieval-augmented generation pipelines",
            "own inference latency and cost for production models",
            "collaborate with product on prompt and UX design",
        ],
        employers=["Solstice AI", "Northfield Labs", "Veridian Systems", "Harborline Technologies"],
        titles=["AI Engineer", "Machine Learning Engineer", "Applied AI Engineer"],
        bullet_templates=[
            "Built a {skill}-based service that {metric}",
            "Implemented {skill} to support production inference, {metric}",
            "Designed and deployed a {skill} pipeline, {metric}",
            "Owned the {skill} integration end to end, {metric}",
        ],
        metrics=[
            "reducing response latency by 35%",
            "cutting inference cost by 28%",
            "serving over 50,000 requests per day",
            "improving retrieval accuracy from 71% to 89%",
            "shortening the release cycle from two weeks to three days",
        ],
        degrees=["BSc Computer Science", "MSc Artificial Intelligence", "MEng Software Engineering"],
    ),
    Role(
        name="ML Engineer",
        all_skills=[
            "Python", "Scikit-learn", "PyTorch", "TensorFlow", "MLflow", "Docker",
            "Kubernetes", "AWS", "Airflow", "feature stores", "model monitoring",
            "A/B testing", "Spark", "SQL", "CI/CD", "REST APIs", "XGBoost",
            "batch inference", "real-time inference", "data versioning",
        ],
        core_skills=["Python", "Scikit-learn", "SQL"],
        responsibilities=[
            "productionise machine learning models at scale",
            "build and maintain training and inference pipelines",
            "monitor model performance and drift in production",
            "partner with data science to operationalise research models",
        ],
        employers=["Cobalt Analytics", "Ridgeline Data", "Fenwick Systems", "Alderbrook Tech"],
        titles=["ML Engineer", "Machine Learning Engineer", "MLOps Engineer"],
        bullet_templates=[
            "Deployed {skill} models to production, {metric}",
            "Built a {skill} pipeline that {metric}",
            "Automated model retraining using {skill}, {metric}",
            "Scaled {skill} infrastructure to support the team, {metric}",
        ],
        metrics=[
            "reducing training time by 40%",
            "increasing model accuracy by 6 points",
            "cutting infrastructure cost by 22%",
            "supporting 12 production models",
            "reducing deployment failures by half",
        ],
        degrees=["BSc Computer Science", "MSc Machine Learning", "BEng Software Engineering"],
    ),
    Role(
        name="Data Scientist",
        all_skills=[
            "Python", "R", "SQL", "Pandas", "Scikit-learn", "statistical modelling",
            "hypothesis testing", "Tableau", "Power BI", "regression",
            "clustering", "time series forecasting", "NLP", "experiment design",
            "causal inference", "Spark", "dbt", "PyTorch", "XGBoost",
        ],
        core_skills=["Python", "SQL", "Pandas", "statistical modelling"],
        responsibilities=[
            "design and analyse experiments to guide product decisions",
            "build predictive models for business metrics",
            "translate ambiguous business questions into analysis",
            "present findings to non-technical stakeholders",
        ],
        employers=["Marrow Insights", "Beacon Retail Group", "Halcyon Health", "Tidewater Finance"],
        titles=["Data Scientist", "Senior Data Scientist", "Applied Data Scientist"],
        bullet_templates=[
            "Built a {skill} model that {metric}",
            "Ran {skill} analysis to {metric}",
            "Explored a business question using {skill}, {metric}",
            "Delivered a {skill}-driven dashboard that {metric}",
        ],
        metrics=[
            "improving forecast accuracy by 18%",
            "driving a 9% lift in conversion",
            "informing a decision that saved £400k annually",
            "reducing churn by 11%",
            "cutting reporting time from two days to two hours",
        ],
        degrees=["MSc Data Science", "BSc Statistics", "MSc Applied Mathematics"],
    ),
    Role(
        name="Data Engineer",
        all_skills=[
            "Python", "SQL", "Spark", "PySpark", "Airflow", "dbt", "Kafka",
            "AWS", "GCP", "Azure", "Snowflake", "Redshift", "BigQuery",
            "data modelling", "ETL", "ELT", "data warehousing", "Docker",
            "Terraform", "CI/CD", "streaming pipelines",
        ],
        core_skills=["Python", "SQL", "ETL", "data warehousing"],
        responsibilities=[
            "design and maintain scalable data pipelines",
            "own data quality and reliability across the warehouse",
            "build infrastructure for analytics and ML teams",
            "optimise pipeline cost and performance",
        ],
        employers=["Pinecrest Data", "Milbank Systems", "Greystone Analytics", "Ashford Cloud"],
        titles=["Data Engineer", "Senior Data Engineer", "Analytics Engineer"],
        bullet_templates=[
            "Built a {skill} pipeline that {metric}",
            "Migrated the warehouse to {skill}, {metric}",
            "Automated {skill} workflows, {metric}",
            "Designed a {skill}-based ingestion layer, {metric}",
        ],
        metrics=[
            "processing 2TB of data daily",
            "reducing pipeline runtime by 45%",
            "cutting warehouse cost by 30%",
            "improving data freshness from daily to hourly",
            "eliminating 90% of manual data fixes",
        ],
        degrees=["BSc Computer Science", "MSc Data Engineering", "BEng Information Systems"],
    ),
    Role(
        name="NLP Engineer",
        all_skills=[
            "Python", "spaCy", "NLTK", "Hugging Face Transformers", "BERT",
            "named entity recognition", "text classification", "tokenisation",
            "PyTorch", "TensorFlow", "topic modelling", "sentiment analysis",
            "information extraction", "LLM fine-tuning", "prompt engineering",
            "vector databases", "FastAPI", "Docker", "AWS", "evaluation metrics",
        ],
        core_skills=["Python", "Hugging Face Transformers", "text classification"],
        responsibilities=[
            "build NLP models for production text understanding systems",
            "fine-tune language models for domain-specific tasks",
            "design evaluation frameworks for text generation quality",
            "collaborate with linguists and product on annotation guidelines",
        ],
        employers=["Larkspur NLP", "Fenmore Language Systems", "Corvid Analytics", "Wrenfield AI"],
        titles=["NLP Engineer", "Applied NLP Scientist", "Language AI Engineer"],
        bullet_templates=[
            "Fine-tuned a {skill} model that {metric}",
            "Built a {skill} system that {metric}",
            "Designed an evaluation pipeline using {skill}, {metric}",
            "Implemented {skill} for the production text pipeline, {metric}",
        ],
        metrics=[
            "improving F1 score from 0.74 to 0.89",
            "reducing manual review effort by 60%",
            "cutting inference latency by 25%",
            "increasing entity extraction precision by 15 points",
            "processing 1 million documents weekly",
        ],
        degrees=["MSc Computational Linguistics", "MSc Natural Language Processing", "BSc Computer Science"],
    ),
    Role(
        name="MLOps Engineer",
        all_skills=[
            "Python", "Docker", "Kubernetes", "Terraform", "CI/CD", "MLflow",
            "Kubeflow", "AWS", "GCP", "Azure", "model monitoring", "model registry",
            "feature stores", "GitHub Actions", "Prometheus", "Grafana",
            "infrastructure as code", "batch inference", "real-time inference", "Helm",
        ],
        core_skills=["Python", "Docker", "Kubernetes", "CI/CD"],
        responsibilities=[
            "build and operate ML infrastructure and deployment pipelines",
            "implement monitoring and alerting for production models",
            "own the model release process end to end",
            "reduce time from trained model to production deployment",
        ],
        employers=["Ironbridge Platform", "Castellan Cloud", "Redbrook Systems", "Thistledown Tech"],
        titles=["MLOps Engineer", "ML Platform Engineer", "DevOps Engineer, Machine Learning"],
        bullet_templates=[
            "Built a {skill}-based deployment pipeline that {metric}",
            "Implemented {skill} to track production model health, {metric}",
            "Automated the release process using {skill}, {metric}",
            "Migrated infrastructure to {skill}, {metric}",
        ],
        metrics=[
            "cutting deployment time from days to minutes",
            "reducing production incidents by 50%",
            "supporting 20+ models in production",
            "cutting infrastructure spend by 33%",
            "achieving 99.9% pipeline uptime",
        ],
        degrees=["BSc Computer Science", "MEng Software Engineering", "BSc Information Technology"],
    ),
    Role(
        name="Data Analyst",
        all_skills=[
            "SQL", "Excel", "Tableau", "Power BI", "Python", "Pandas",
            "data visualisation", "dashboarding", "A/B testing", "reporting",
            "statistical analysis", "stakeholder management", "Looker", "R",
            "data cleaning", "KPI tracking", "cohort analysis", "funnel analysis",
        ],
        core_skills=["SQL", "Excel", "reporting"],
        responsibilities=[
            "build dashboards and reports for business stakeholders",
            "analyse trends to support commercial decisions",
            "maintain data accuracy across reporting tools",
            "partner with teams to define and track KPIs",
        ],
        employers=["Meadowbrook Retail", "Kingsley Commerce", "Oakhaven Media", "Sterling Consumer"],
        titles=["Data Analyst", "Business Analyst", "Reporting Analyst"],
        bullet_templates=[
            "Built a {skill} summary view that {metric}",
            "Analysed {skill} data to {metric}",
            "Automated {skill} workflows, {metric}",
            "Delivered {skill}-based insights that {metric}",
        ],
        metrics=[
            "cutting turnaround time by 70%",
            "informing a 12% increase in retention",
            "saving the team 5 hours per week",
            "improving forecast accuracy by 10%",
            "surfacing £150k in cost savings",
        ],
        degrees=["BSc Business Analytics", "BSc Economics", "BA Mathematics"],
    ),
    Role(
        name="BI Analyst",
        all_skills=[
            "SQL", "Power BI", "Tableau", "Looker", "DAX", "data modelling",
            "ETL", "dbt", "Excel", "reporting automation", "KPI design",
            "stakeholder management", "Python", "data warehousing", "Snowflake",
            "dashboarding", "self-service analytics",
        ],
        core_skills=["SQL", "Power BI", "reporting automation"],
        responsibilities=[
            "own the business intelligence stack for the organisation",
            "design and maintain executive dashboards",
            "translate business requirements into data models",
            "enable self-service analytics across teams",
        ],
        employers=["Bramwell Group", "Northgate Commerce", "Silverline Retail", "Ashworth Holdings"],
        titles=["BI Analyst", "BI Developer", "Business Intelligence Analyst"],
        bullet_templates=[
            "Built a {skill}-based reporting suite that {metric}",
            "Designed {skill} models to {metric}",
            "Automated {skill} refreshes, {metric}",
            "Delivered executive reporting using {skill}, {metric}",
        ],
        metrics=[
            "cutting manual reporting by 80%",
            "reducing report load time by 60%",
            "enabling self-service access for 200+ users",
            "improving data accuracy from 91% to 99%",
            "saving 15 hours of analyst time weekly",
        ],
        degrees=["BSc Business Information Systems", "BSc Economics", "MSc Business Analytics"],
    ),
    Role(
        name="LLM Engineer",
        all_skills=[
            "Python", "PyTorch", "Hugging Face Transformers", "LoRA", "QLoRA",
            "PEFT", "RLHF", "prompt engineering", "RAG", "vector databases",
            "LangChain", "LlamaIndex", "evaluation harnesses", "distributed training",
            "quantisation", "inference optimisation", "FastAPI", "Docker", "AWS", "vLLM",
        ],
        core_skills=["Python", "PyTorch", "Hugging Face Transformers"],
        responsibilities=[
            "fine-tune and evaluate large language models for production use",
            "build evaluation harnesses for generation quality and safety",
            "optimise inference cost and latency for LLM serving",
            "design retrieval and grounding strategies to reduce hallucination",
        ],
        employers=["Greylock Language AI", "Cinderhall Systems", "Wychwood Models", "Falconridge AI"],
        titles=["LLM Engineer", "Applied LLM Engineer", "Foundation Model Engineer"],
        bullet_templates=[
            "Fine-tuned a model using {skill}, {metric}",
            "Built an evaluation harness with {skill}, {metric}",
            "Sped up model serving using {skill}, {metric}",
            "Implemented {skill} to reduce hallucination, {metric}",
        ],
        metrics=[
            "reducing hallucination rate by 40%",
            "cutting inference cost by 45%",
            "improving eval pass rate from 68% to 92%",
            "halving GPU memory usage",
            "reducing latency from 2.1s to 0.6s",
        ],
        degrees=["MSc Artificial Intelligence", "MSc Machine Learning", "BSc Computer Science"],
    ),
]

ROLE_BY_NAME = {r.name: r for r in ROLES}
