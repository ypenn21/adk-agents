# IT Bug Assistant Agent

The Bug Assistant is a sample agent hosted on django designed to help IT Support and Software Developers triage, manage, and resolve software issues. This agent uses ADK Python, PostgreSQL database, Gemini, MCP server, RAG, and Google Search to assist IT in triaging. 

## Agent Flow
IT Support triggers the Bug Assistant Agent

**The agent:**

Queries Gemini 3.7 Flash for AI insights

Connects to MCP Toolbox, which in turn interacts with the Bug Ticket Database

### How the Agent Makes Decisions (ADK 2.0 Graph Workflow)

The agent (`BugTicketWorkflow` in [`adk_bug_ticket_agent/workflow_graph.py`](adk_bug_ticket_agent/workflow_graph.py)) orchestrates requests through a deterministic, multi-stage graph across [`adk_bug_ticket_agent/nodes.py`](adk_bug_ticket_agent/nodes.py), [`adk_bug_ticket_agent/sub_agents.py`](adk_bug_ticket_agent/sub_agents.py), and [`adk_bug_ticket_agent/schemas.py`](adk_bug_ticket_agent/schemas.py):

1. **Session Context Enrichment & Isolation (`enrich_session_context`)**: Injects `current_date` and `user_query`, resets all per-turn routing/payload keys (`intent_classification`, `search_query`, `update_payload`, `create_payload`, `db_operation_result`, `web_search_result`) to `None` to prevent cross-turn state pollution, and preserves `last_ticket_id` across turns for pronoun resolution (e.g., *"update it to Closed"*).
2. **Intent Classification & Routing (`intent_router_agent` + `dispatch_intent_route`)**: Classifies the user request into one of five deterministic branches: `clarify`, `create`, `update`, `search`, or `external_search`.
3. **Branch-Specific Extraction & MCP Tool Dispatch**: Extracts validated Pydantic payloads (`TicketCreatePayload`, `TicketUpdatePayload`, `TicketSearchQuery`), normalizes natural ticket IDs (`"ticket-id 10"`, `"#10"`, `"TCK-10"` $\rightarrow$ `"10"`), and invokes the exact PostgreSQL MCP Toolbox tool.
4. **Post-Query Routing & Solution Synthesis (`execute_ticket_query` $\rightarrow$ `external_web_search_agent` $\rightarrow$ `format_final_response`)**: Evaluates whether to return internal database records immediately (`has_results`), run a compound web search for fixes based on a retrieved ticket's title and description (`research_solutions`), or fall back to external web research when zero internal records match (`fallback_web_search`).

#### 1. End-to-End Graph Decision Architecture

```mermaid
flowchart TD
    Start(["User Message"]) --> Enrich["[Node] enrich_session_context<br/>• Injects current_date & user_query<br/>• Resets per-turn state keys to None<br/>• Preserves cross-turn last_ticket_id"]

    Enrich --> Classify{"1. Intent Classification<br/>intent_router_agent /<br/>_classify_intent_deterministic"}

    %% Classification Rules
    Classify -- "Mentions Ticket + Web Solutions?<br/>('find ticket 10 and solutions on websearch')" --> Dispatch
    Classify -- "Update Verbs?<br/>(update, set, mark, close, resolve)" --> CheckTID{"Ticket ID found in text<br/>or contextual 'it'/'that'<br/>via last_ticket_id?"}
    CheckTID -- "Yes" --> Dispatch
    CheckTID -- "No (Missing ID)" --> Dispatch
    Classify -- "Create Verbs?<br/>(create, report, file, log new bug)" --> Dispatch
    Classify -- "Search Verbs / ID / Status /<br/>Priority / 'Show all tickets'?" --> Dispatch
    Classify -- "Pure External CVE / Docs?" --> Dispatch

    Dispatch{"2. [Node] dispatch_intent_route<br/>Evaluates TicketClassificationResult"}

    %% Branch 1: Clarify
    Dispatch -- "route = 'clarify'" --> ClarifyLLM["[LLM] clarification_agent<br/>Asks user for missing ticket_id or details"]
    ClarifyLLM --> EndNode(["Final Markdown Response"])

    %% Branch 2: Create
    Dispatch -- "route = 'create'" --> CreateExtract["[Extractor] create_ticket_extractor_agent<br/>Outputs TicketCreatePayload"]
    CreateExtract --> DedupCheck{"[Node] execute_create_with_dedup<br/>Calls MCP 'search-tickets' first"}
    DedupCheck -- "Duplicate Found" --> SetDedup["Returns existing duplicate warning"]
    DedupCheck -- "Unique Bug" --> CreateMCP["Calls MCP 'create-new-ticket'<br/>Updates state['last_ticket_id']"]
    SetDedup --> FormatNode
    CreateMCP --> FormatNode

    %% Branch 3: Update
    Dispatch -- "route = 'update'" --> UpdateExtract["[Extractor] update_ticket_extractor_agent<br/>Outputs TicketUpdatePayload<br/>Normalizes ticket_id ('ticket-id 10' -> '10')"]
    UpdateExtract --> ExecUpdate["[Node] execute_ticket_update<br/>• Calls 'update-ticket-status' (if new_status)<br/>• Calls 'update-ticket-priority' (if new_priority)<br/>• Calls 'get-ticket-by-id' to verify<br/>• Updates state['last_ticket_id']"]
    ExecUpdate --> FormatNode

    %% Branch 4: Search
    Dispatch -- "route = 'search'" --> SearchExtract["[Extractor] search_ticket_extractor_agent<br/>Outputs TicketSearchQuery<br/>Sets query_mode & research_solutions flag"]
    SearchExtract --> QueryModeDecision{"3. [Node] execute_ticket_query<br/>Selects MCP Tool by query_mode"}

    QueryModeDecision -- "by_id" --> MCPById["MCP: get-ticket-by-id"]
    QueryModeDecision -- "by_date_range" --> MCPByDate["MCP: get-tickets-by-date-range"]
    QueryModeDecision -- "by_status" --> MCPByStatus["MCP: get-tickets-by-status<br/>(+ secondary priority filter)"]
    QueryModeDecision -- "by_priority" --> MCPByPriority["MCP: get-tickets-by-priority<br/>(+ secondary status filter)"]
    QueryModeDecision -- "by_assignee" --> MCPByAssignee["MCP: get-tickets-by-assignee"]
    QueryModeDecision -- "all" --> MCPAll["MCP: get-all-tickets<br/>(Fallback: get-tickets-by-status '')"]
    QueryModeDecision -- "semantic_search" --> MCPSemantic["MCP: search-tickets"]

    MCPById & MCPByDate & MCPByStatus & MCPByPriority & MCPByAssignee & MCPAll & MCPSemantic --> PostQueryRoute{"4. Post-Query Routing<br/>Evaluates DB rows & flags"}

    PostQueryRoute -- "research_solutions == True<br/>route = 'research_solutions'" --> BuildWebQuery["Builds web_search_query from<br/>Ticket Title + Description"]
    BuildWebQuery --> WebSearchLLM

    PostQueryRoute -- "0 rows & allow_web_fallback == True<br/>route = 'fallback_web_search'" --> WebSearchLLM
    PostQueryRoute -- "Default<br/>route = 'has_results'" --> FormatNode

    %% Branch 5: External Search
    Dispatch -- "route = 'external_search'" --> WebSearchLLM["[LLM] external_web_search_agent<br/>Runs Google Search / Synthesizes<br/>Troubleshooting Solutions"]

    WebSearchLLM --> FormatNode["[Node] format_final_response<br/>• Renders Markdown Ticket Table<br/>• Renders specific empty-filter notice<br/>• Appends 🌐 Suggested Solutions & Web Research"]
    FormatNode --> EndNode
```

#### 2. Search Query Mode Decision Tree (`_extract_search_query_deterministic`)

When the top-level intent routes to `search`, the search extractor evaluates the query against a strict priority waterfall (and sets `research_solutions = True` whenever solution or web-search keywords appear):

```mermaid
flowchart TD
    SearchInput(["User Search Query"]) --> CheckSol["Flag Check: Does query mention<br/>'solutions', 'websearch', 'how to fix', 'workaround'?<br/>Sets research_solutions = True / False"]
    CheckSol --> Step1{"Priority 1: Explicit Ticket ID?<br/>('TCK-123', 'ticket-id 10', '#10',<br/>or pronoun 'it' with last_ticket_id)"}

    Step1 -- "Yes" --> ModeByID["query_mode = BY_ID<br/>MCP: get-ticket-by-id"]
    Step1 -- "No" --> Step2{"Priority 2: Date Range?<br/>('this week', 'today', 'created this...')"}

    Step2 -- "Yes" --> ModeByDate["query_mode = BY_DATE_RANGE<br/>MCP: get-tickets-by-date-range"]
    Step2 -- "No" --> Step3{"Priority 3: Status Keyword?<br/>('open', 'in progress', 'closed', 'resolved')"}

    Step3 -- "Yes" --> ModeByStatus["query_mode = BY_STATUS<br/>MCP: get-tickets-by-status<br/>(Also captures priority if present)"]
    Step3 -- "No" --> Step4{"Priority 4: Priority Keyword?<br/>('P0'–'P3', 'critical', 'high', 'medium', 'low')"}

    Step4 -- "Yes" --> ModeByPriority["query_mode = BY_PRIORITY<br/>MCP: get-tickets-by-priority"]
    Step4 -- "No" --> Step5{"Priority 5: Assignee Email?<br/>(matches user@domain.tld)"}

    Step5 -- "Yes" --> ModeByAssignee["query_mode = BY_ASSIGNEE<br/>MCP: get-tickets-by-assignee"]
    Step5 -- "No" --> Step6{"Priority 6: Unfiltered All?<br/>('show all tickets', 'list tickets',<br/>no topic qualifier like 'about...')"}

    Step6 -- "Yes" --> ModeAll["query_mode = ALL<br/>MCP: get-all-tickets"]
    Step6 -- "No" --> ModeSemantic["Priority 7: Default<br/>query_mode = SEMANTIC_SEARCH<br/>MCP: search-tickets"]
```

#### Key Decision Gates
* **Compound Ticket + Web Search Priority**: When a user asks to both look up a ticket and search the web for fixes (e.g., *"find ticket-id 10 and find solutions on websearch"*), the classifier routes to `search` with `research_solutions=True` (rather than jumping straight to `external_search`). This guarantees the agent fetches the ticket's title and description from PostgreSQL first via `execute_ticket_query`, constructs a contextualized `web_search_query`, traverses the `research_solutions` edge into `external_web_search_agent`, and renders both the ticket table and troubleshooting steps in `format_final_response`.
* **Ambiguous Update Guardrail**: When an update verb is detected (`update`, `set`, `close`, `resolve`), the classifier verifies that either an explicit ticket ID is present or a contextual pronoun (`it`, `that ticket`) can be resolved via `last_ticket_id`. If neither exists, it routes to `clarify` instead of guessing a ticket ID.
* **Duplicate Prevention on Ticket Creation**: Before inserting a new ticket via `create-new-ticket`, `execute_create_with_dedup` runs `search-tickets` against the bug title/description and halts creation with a warning if a matching open ticket already exists.

## Key Features

* **Components:**        Tools, Database, RAG, Google Search 
* **MVP:**          Bug Support for IT support reps

*   **MCP Toolbox for Databases:** [MCP Toolbox for Databases](https://github.com/googleapis/genai-toolbox) to provide database-specific tools to our agent.

## Setup and Installation

### Dependencies 

- Python 3.10+
- [`pyproject.toml`](pyproject.toml)

Install the python 3.12 locally and confirm it as the default:
```shell
pyenv install 3.12.4
pyenv global 3.12.4
python3 -m venv .venv #check notification in vscode and click click yes
```

### Installation

1. Clone the repository:

```bash
git clone git@github.com:ypenn21/adk-agents.git
cd adk-agents
```

2. Configure environment variables (via `.env.example` file):

There are two different ways to call Gemini models:

- Calling Gemini models through Vertex AI APIs on Google Cloud.
- Calling the Gemini API directly using an API key created via Google AI Studio.

<details open>
<summary>Gemini API Key</summary> 

Get an API Key from Google AI Studio: https://aistudio.google.com/apikey

Create a `.env` file by running the following (replace `<your_api_key_here>` with your API key):

```sh
echo "GOOGLE_GENAI_USE_VERTEXAI=FALSE" >> .env \
&& echo "GOOGLE_API_KEY=<your_api_key_here>" >> .env
```

</details>

<details>
<summary>Vertex AI</summary>

To use Vertex AI, you will need to [create a Google Cloud project](https://developers.google.com/workspace/guides/create-project) , [enable Vertex AI](https://cloud.google.com/vertex-ai/docs/start/cloud-environment), and `gcloud` CLI ([Installation instructions](https://cloud.google.com/sdk/docs/install))


Authenticate and enable Vertex AI API:

```bash
gcloud auth login
# Replace <your_project_id> with your project ID
gcloud config set project <your_project_id>
gcloud services enable aiplatform.googleapis.com
```

Create a `.env` file by running the following (replace `<your_project_id>` with your project ID):
```sh
echo "GOOGLE_GENAI_USE_VERTEXAI=TRUE" >> .env \
&& echo "GOOGLE_CLOUD_PROJECT=<your_project_id>" >> .env \
&& echo "GOOGLE_CLOUD_LOCATION=us-central1" >> .env
```

> Deploying to Cloud Run use Vertex AI instead.
</details>


There is an example `.env` file located at [.env.example](.env.example) if you would like to
verify your `.env` was set up correctly.

Source the `.env` file into your environment:

```bash
set -o allexport && source .env && set +o allexport
```

3. Download [MCP Toolbox for Databases](https://github.com/googleapis/genai-toolbox)

```bash
export OS="linux/amd64" # one of linux/amd64, darwin/arm64, darwin/amd64, or windows/amd64
curl -O --output-dir mcp-servers/mcp-toolbox https://storage.googleapis.com/genai-toolbox/v0.6.0/$OS/toolbox
chmod +x mcp-servers/mcp-toolbox/toolbox
```

3. Create a VPC

```bash
gcloud compute networks create default \
    --subnet-mode=auto \
    --bgp-routing-mode=DYNAMIC_ROUTING_MODE \
    --mtu=MTU
```

## Deploy to GCP 

These instructions walk through the process of deploying the Software Bug Assistant agent to Google Cloud, including Cloud Run and Cloud SQL (PostgreSQL). This setup also adds RAG capabilities to the tickets database, using the [google_ml_integration](https://cloud.google.com/blog/products/ai-machine-learning/google-ml-intergration-extension-for-cloud-sql) vector plugin for Cloud SQL, and the `text-embeddings-005` model from Vertex AI.

![](images/adk-cloud-architecture.png)

*Note you can use Vertexai or AI Studio api key

### Presetup 

- `gcloud` CLI ([Installation instructions](https://cloud.google.com/sdk/docs/install))
- A Google Cloud project

### 1 - Authenticate the Google Cloud CLI, and enable Google Cloud APIs. 

```
gcloud auth login
gcloud auth application-default login 

export PROJECT_ID="<YOUR_PROJECT_ID>"
gcloud config set project $PROJECT_ID

gcloud services enable sqladmin.googleapis.com \
   compute.googleapis.com \
   cloudresourcemanager.googleapis.com \
   servicenetworking.googleapis.com \
   aiplatform.googleapis.com
```

### 2 - Create a Cloud SQL (Postgres) instance. 

```bash
gcloud sql instances create adk \
--database-version=POSTGRES_16 \
--tier=db-custom-1-3840 \
--region=us-central1 \
--edition=ENTERPRISE \
--enable-google-ml-integration \
--database-flags cloudsql.enable_google_ml_integration=on \
--root-password=admin
```

### 3 - Create a SQL database, and grant Cloud SQL service account access to Vertex AI. 

This step is necessary for creating vector embeddings (Agent RAG search).

```bash 
gcloud sql databases create tickets-db --instance=adk

SERVICE_ACCOUNT_EMAIL=$(gcloud sql instances describe adk --format="value(serviceAccountEmailAddress)")
echo $SERVICE_ACCOUNT_EMAIL

gcloud projects add-iam-policy-binding $PROJECT_ID --member="serviceAccount:$SERVICE_ACCOUNT_EMAIL" --role="roles/aiplatform.user"
```

### 4 - Set up the db table. 

From the Cloud Console (Cloud SQL), open **Cloud SQL Studio**. 

Log into the `tickets-db` database using the `postgres` user (password: `admin`, but note you can change to a more secure password under Cloud SQL > Primary Instance > Users).


Open a new **Editor** tab. Then, paste in the SQL code from [`sql/data.sql`](sql/data.sql) to set up the table and create vector embeddings.

### 5 - Load in sample data. 

Run the SQL code from [`sql/data.sql`](sql/data.sql) to load in sample data.

```

### 6 - Create a trigger to update the `updated_time` field when a record is updated.

```SQL
CREATE OR REPLACE FUNCTION update_updated_time_tickets()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_time = NOW();  -- Set the updated_time to the current timestamp
    RETURN NEW;                -- Return the new row
END;
$$ language 'plpgsql';        

CREATE TRIGGER update_tickets_updated_time
BEFORE UPDATE ON tickets
FOR EACH ROW                  -- This means the trigger fires for each row affected by the UPDATE statement
EXECUTE PROCEDURE update_updated_time_tickets();
```


### 7 - Create vector embeddings from the `description` field.

```SQL
ALTER TABLE tickets ADD COLUMN embedding vector(768) GENERATED ALWAYS AS (embedding('text-embedding-005',description)) STORED;
```

**Retrieval-Augmented Generation (RAG):** Leverages Cloud SQL's built-in [Vertex AI ML Integration](https://cloud.google.com/sql/docs/postgres/integrate-cloud-sql-with-vertex-ai) to fetch relevant/duplicate software bugs.

### 8 - Verify that the database is ready.

From Cloud SQL studio, run:

```SQL
SELECT * FROM tickets;
```
### 9 - Cloud Run Connectivity to Cloud Sql


> [!NOTE]    
> 
> Create VPC Network Peering connection between your VPC and Google's service producer VPC (assuming you have a [vpc called default if not create one](https://cloud.google.com/vpc/docs/create-modify-vpc-networks#gcloud)
).
> 
```bash
gcloud compute networks create default \
    --subnet-mode=auto \
    --bgp-routing-mode=DYNAMIC_ROUTING_MODE \
    --mtu=MTU
```

Navigate to the Cloud Sql instance called adk, and create the private ip, and connect to the VPC. This is the same vpc you need enable direct vpc-egress on Cloud Run deployment.
![](images/cloud-sql-instance.png)

*Note you can also connect to Cloud Sql with [PSC connectivity](https://cloud.google.com/sql/docs/mysql/configure-private-service-connect), but for simplicity sake we will go with peering & PSA.


### 10 - Deploy the MCP Toolbox for Databases server to Cloud Run 

Now that we have a Cloud SQL database, we can deploy the MCP Toolbox for Databases server to Cloud Run and point it at our Cloud SQL instance.

First, update `mcp-servers/mcp-toolbox/tools.yaml` for your Cloud SQL instance: 

```yaml
  postgresql:
    kind: cloud-sql-postgres
    project: ${PROJECT_ID}
    region: us-central1
    instance: software-assistant
    database: tickets-db
    user: ${DB_USER}
    password: ${DB_PASS}
    # ipType: "private" default is public set to private if disable public ip
```

Then, configure Toolbox's Cloud Run service account to access both Secret Manager and Cloud SQL. Secret Manager is where we'll store our `tools.yaml` file because it contains sensitive Cloud SQL credentials. 

Note - run this from the top-level `adk_bug_ticket_agent/` directory. 

```bash 
gcloud services enable run.googleapis.com \
   cloudbuild.googleapis.com \
   artifactregistry.googleapis.com \
   iam.googleapis.com \
   secretmanager.googleapis.com
                       
gcloud iam service-accounts create toolbox-identity

gcloud projects add-iam-policy-binding $PROJECT_ID \
    --member serviceAccount:toolbox-identity@$PROJECT_ID.iam.gserviceaccount.com \
    --role roles/secretmanager.secretAccessor

gcloud projects add-iam-policy-binding $PROJECT_ID \
    --member serviceAccount:toolbox-identity@$PROJECT_ID.iam.gserviceaccount.com \
    --role roles/cloudsql.client

gcloud secrets create tools --data-file=mcp-servers/mcp-toolbox/tools.yaml
```

Now we can deploy Toolbox to Cloud Run. We'll use the latest [release version](https://github.com/googleapis/genai-toolbox/releases) of the MCP Toolbox image (we don't need to build or deploy the `toolbox` from source.)

```bash
gcloud run deploy toolbox \
    --image us-central1-docker.pkg.dev/database-toolbox/toolbox/toolbox:latest \
    --service-account toolbox-identity \
    --region us-central1 \
    --set-secrets "/app/tools.yaml=tools:latest" \
    --set-env-vars="PROJECT_ID=$PROJECT_ID,DB_USER=postgres,DB_PASS=admin" \
    --args="--tools-file=/app/tools.yaml","--address=0.0.0.0","--port=8080","--enable-api" \
    --network=default \
    --subnet=default \
    --vpc-egress=private-ranges-only \
    --allow-unauthenticated
```

Verify that the Toolbox is running by getting the Cloud Run logs: 

```bash 
gcloud run services logs read toolbox --region us-central1
```

Save the Cloud Run URL for the Toolbox service as an environment variable.

```bash
export MCP_TOOLBOX_URL=$(gcloud run services describe toolbox --region us-central1 --format "value(status.url)")
```

Now we are ready to deploy the ADK Python agent to Cloud Run! :rocket:

### 11 - Create an Artifact Registry repository.

This is where we'll store the agent container image.

```bash
gcloud artifacts repositories create adk \
  --repository-format=docker \
  --location=us-central1 \
  --description="Repository for ADK Python sample agents" \
  --project=$PROJECT_ID
```

### 12 - Containerize the ADK Python agent. 

Build the container image and push it to Artifact Registry with Cloud Build.

```bash
#custom ui with django web framework
gcloud builds submit . --config cloudbuild-django.yaml

#for adk web ui use this build instead
gcloud builds submit . --config cloudbuild-adk-web.yaml
```

### 13 - Create Rag Engine Corpus in Vertexai *Optional

Navigate to the Rag Engine in Vertexai and create a new corpus called user-chat-history
![](images/vertexai-rag.png)

Once its done. Click on the corpus and click on details to get the Resource name to use in your python adk app. 
```bash
# set using Resource name
export RAG_CORPUS="projects/project-id/locations/region/ragCorpora/rag-corpus-id"
```

### 14 - Deploy the agent to Cloud Run 

You need enable direct vpc-egress on Cloud Run deployment to connect to the Cloud Sql. Network is the same one with the private ip connection to Cloud Sql. Subnet can be any on the network.

```bash
export MCP_TOOLBOX_URL=$(gcloud run services describe toolbox --region us-central1 --format "value(status.url)")
export PROJECT_ID="project-id"
# set using Resource name
# export RAG_CORPUS="projects/project-id/locations/region/ragCorpora/rag-corpus-id"
export DB_URL="postgresql+asyncpg://postgres:pword@internal-ip-address:5432/tickets-db"
export PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')

#the default service account is ${PROJECT_NUMBER}-compute@developer.gserviceaccount.com for cloud run. add aiplatform permission
gcloud projects add-iam-policy-binding $PROJECT_ID \
    --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
    --role="roles/aiplatform.user"


#deploy adk custom ui with django
gcloud run deploy adk-agent-bug-assist \
  --image=us-central1-docker.pkg.dev/genai-apps-25/adk/adk-agent-bug-assist:latest \
  --region=us-central1 \
  --allow-unauthenticated \
  --cpu=4 \
  --memory=2Gi \
  --network=default \
  --subnet=default \
  --vpc-egress=private-ranges-only \
  --set-env-vars=GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=us-central1,GOOGLE_GENAI_USE_VERTEXAI=TRUE,MCP_TOOLBOX_URL=$MCP_TOOLBOX_URL,DJANGO=true,AGENT_URL=https://adk.us-central1.run.app,DB_URL=postgresql+asyncpg://postgres:$DB_PASS@$internal-ip:5432/tickets-db

#deploy a2a custom
gcloud run deploy adk-a2a-agent-bug-assist \
  --image=us-central1-docker.pkg.dev/$PROJECT_ID/adk/adk-agent-a2a-bug-assist:latest \
  --region=us-central1 \
  --allow-unauthenticated \
  --cpu=4 \
  --memory=2Gi \
  --network=default \
  --subnet=default \
  --vpc-egress=private-ranges-only \
  --set-env-vars=GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=us-central1,GOOGLE_GENAI_USE_VERTEXAI=TRUE,MCP_TOOLBOX_URL=$MCP_TOOLBOX_URL,DJANGO=false,AGENT_URL=https://adk.us-central1.run.app

#deploy adk web ui bootstrapped
gcloud run deploy adk-web-ui \
   --image=us-central1-docker.pkg.dev/$PROJECT_ID/adk/adk-web-ui-agent-bug-assist:latest \
   --region=us-central1 \
   --allow-unauthenticated \
   --cpu=4 \
   --memory=2Gi \
   --network=vpc-demo-rag \
   --subnet=subnet-psc-ew1 \
   --vpc-egress=private-ranges-only \
   --set-env-vars=GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=us-central1,GOOGLE_GENAI_USE_VERTEXAI=TRUE,MCP_TOOLBOX_URL=$MCP_TOOLBOX_URL
```
Check log to see that this deployment is successfully.

### Alternatively Deploy the Agent to Agent Engine & Register Agent to Gemini Enterprise:

[`Deploying To Agent Engine`](deploy_agent_engine.py)

[`Skip to Register to Gemini enterprise`](https://github.com/ypenn21/adk-agents/blob/main/README.md#it-bug-assistant-agent-register-command)


### 15 - Test the Cloud Run Agent

Open the Cloud Run Service URL outputted by the previous step. 

You should see the Web UI for the Software Bug Assistant. At https://cloud-run-host.com/agent/interact/


## Local Environment 

### Presetup

Install PostgreSQL:

- [PostgreSQL - local instance and psql command-line tool](https://www.postgresql.org/download/)


### 1 - Start a local Pgsql

For instance, on Debian-based Linux system: 

```bash
                                                                             
sudo apt-get update                                                                                                                                
                                                                     
sudo apt-get install postgresql postgresql-contrib                                                                                                 
                                                      
sudo systemctl status postgresql                                                                                                                   
                                                                                             
sudo systemctl start postgresql  

```

### 2 - Setup the database

```bash
psql -U postgres
```

Then, initialize the database and `tickets` table by running the queries in [`sql/data.sql`](sql/data.sql).

*note you don't need to create the extension for local environment. Only create the table and insert the records.

```sql
CREATE EXTENSION IF NOT EXISTS google_ml_integration CASCADE;
CREATE EXTENSION IF NOT EXISTS vector CASCADE;
GRANT EXECUTE ON FUNCTION embedding TO postgres;
```

### 3 - Run the MCP Toolbox

[MCP Toolbox for Databases](https://googleapis.github.io/genai-toolbox) is an open-source [Model Context Protocol (MCP)](https://modelcontextprotocol.io/introduction) server for databases including PostgreSQL. It allows you to define "tools" against your database, with matching SQL queries, effectively enabling agent "function-calling" for your database. 

First, [download the MCP toolbox](https://googleapis.github.io/genai-toolbox/getting-started/local_quickstart/) binary if not already installed.

Then, open the `mcp-servers/mcp-toolbox/tools.yaml` file. This is a prebuilt configuration for the MCP Toolbox that defines several SQL tools against the `tickets` table we just created, including getting a ticket by its ID, creating a new ticket, or searching tickets. 

> [!Note]
> Vector search via `search-tickets` is not yet enabled for local development - see Google Cloud setup below.

**Important:** Update the first lines of `tools.yaml` to point to your local Postgres instance, for example: 

```yaml
  postgresql:
    kind: postgres
    host: localhost
    port: 5432
    database: tickets-db
    user: ${DB_USER}
    password: ${DB_PASS}
```

Now you run the toolbox server locally: 

```bash 
cd mcp-servers/mcp-toolbox/
./toolbox --tools-file="tools.yaml" --enable-api
```

You can verify the server is running by opening http://localhost:5000/api/toolset in your browser. 
You should see a JSON response with the list of tools specified in `tools.yaml`. 

```json
{
}
```

Add it as mcp config to your favorite Agent harness. 

```json
    "mcp-tool-box-db": {
       "command": "npx",
       "args": [
         "mcp-remote",
         "http://127.0.0.1:5000/mcp"
       ],
       "transportType": "streamable-http"
     }
```
---------

### 4. Run Python Django:

uncomment the line _memory_service_instance = InMemoryMemoryService() in views.py  [`adk_bug_ticket_agent/views.py`](adk_bug_ticket_agent/views.py).

Once you are done comment the line out again for cloud deployment. 

```bash
#in order to download uv https://docs.astral.sh/uv/getting-started/installation/
source .env.example
rm uv.lock
uv sync
python manage.py runserver 
gunicorn web.wsgi:application
#try the ui: http://127.0.0.1:8000/agent/interact/

#run the adk web ui not using django
uv run adk web

#run a2a
uvicorn adk_bug_ticket_agent.agent:app --host localhost --port 8001
#try the ui: http://127.0.0.1:8001/.well-known/agent-card.json
```

Here are some example requests you may ask the agent:
- "Show me all the tickets with status Open"
- "List the tickets with highest priority"
- "Can you bump the priority of ticket ID 2 to P1?"
- "all bugs that are assigned to user with email user@google.com?"

---

## Running Tests

The test suite is built with [`pytest`](https://docs.pytest.org/) and tests the agent's database session management, URL normalization, and cross-event-loop execution in synchronous web frameworks (Django/WSGI).

### How to Run the Tests

#### 1. Using `uv` (Recommended)

Run all tests in the [`tests/`](tests/) directory:

```bash
uv run pytest tests/
```

#### 2. Using Activated Virtual Environment

If your virtual environment is already activated:

```bash
source .venv/bin/activate
pytest tests/
```

#### 3. Targeted Test Execution

- **Verbose output:**
  ```bash
  uv run pytest -v tests/
  ```

- **Run a specific test file:**
  ```bash
  uv run pytest tests/test_database_session.py
  ```

- **Run a specific test function:**
  ```bash
  uv run pytest tests/test_database_session.py -k "test_normalize_db_url"
  ```

#### 4. Running the CI/CD Agent & LLM Inference Evaluation Suite

- **Run all Tier 1 & Tier 2 offline unit, contract, and cassette replay tests (zero network calls):**
  ```bash
  PYTHONPATH=. uv run pytest .github/scripts/tests/ -v
  ```

- **Run Tier 2 cassette replay & token telemetry pipeline tests specifically:**
  ```bash
  PYTHONPATH=. uv run pytest .github/scripts/tests/eval/test_replay_pipeline.py -v
  ```

- **Run Tier 3 live LLM inference evaluations against Vertex AI / Gemini:**
  ```bash
  mkdir -p reports
  rm -f reports/eval-metrics.json reports/token-usage.json reports/quality-gate-token-usage.json
  PYTHONPATH=.:.github/scripts:.github/scripts/tests/eval uv run pytest .github/scripts/tests/eval/ -m inference --run-inference --junitxml=reports/eval-results.xml -v
  ```

- **Generate the Evaluation Summary (`reports/eval-summary.json` & `reports/eval-summary.md`) and enforce threshold gates:**
  ```bash
  PYTHONPATH=.:.github/scripts:.github/scripts/tests/eval uv run python .github/scripts/tests/eval/eval_runner.py --generate-summary --output-dir reports --model gemini-4-hydrogen
  PYTHONPATH=.:.github/scripts:.github/scripts/tests/eval uv run python .github/scripts/tests/eval/eval_runner.py --fail-on-threshold-breach --output-dir reports --model gemini-4-hydrogen
  ```

---

### How the Tests Work

#### Application & Database Session Tests (`tests/test_database_session.py`)

The test suite in [`tests/test_database_session.py`](tests/test_database_session.py) validates the core session and database infrastructure required by Google ADK in Django:

1. **Database URL Normalization (`test_normalize_db_url`)**
   - Verifies that standard PostgreSQL URL schemes (`postgresql://` or `postgres://`) are automatically converted to SQLAlchemy's asynchronous dialect scheme (`postgresql+asyncpg://`).
   - Ensures non-PostgreSQL URLs (such as SQLite `sqlite+aiosqlite://`) remain unchanged.

2. **Database Session Service Initialization (`test_database_session_service_initialization`, `test_database_session_service_with_normalized_url`)**
   - Validates that Google ADK's `DatabaseSessionService` successfully creates an `AsyncEngine` with dialect `postgresql` and driver `asyncpg` without runtime or connection configuration errors.

3. **Singleton Lazy Loading (`test_service_manager_session_service_lazy_load`)**
   - Tests `ServiceManager` in `adk_bug_ticket_agent/agent.py` to confirm that session services are lazily loaded upon first access and that subsequent calls return the cached singleton instance.

4. **Cross-Event-Loop Lifecycle & Concurrency (`test_cross_event_loop_session_service`)**
   - Simulates synchronous Django WSGI / Gunicorn request lifecycles where each HTTP request runs in a new, independent `asyncio` event loop using `asgiref.sync.async_to_sync`.
   - Uses `NullPool` with a temporary database to verify that `DatabaseSessionService` creates and retrieves sessions across different event loops without attaching connections to a closed loop or causing `Attached to a different loop` errors.

5. **Test Configuration & Environment Flagging**
   - Configured in [`pyproject.toml`](pyproject.toml) with `pythonpath = ["."]` so project modules are discoverable.
   - Sets `os.environ["DJANGO"] = "true"` to prevent `agent.py` from attempting to initialize standalone A2A Starlette server applications during unit test execution.

#### LLM Inference Evaluation & Token Telemetry Pipeline (`.github/scripts/tests/`)

For full details on the CI/CD agent evaluation suite, multi-level testing architecture, and token telemetry pipeline, see [`.github/CI_CD.md`](.github/CI_CD.md).

---

### Reference google adk-samples for more samples on adk
https://github.com/google/adk-samples
https://medium.com/google-cloud/2-minute-adk-speed-up-your-agent-with-parallel-tools-56450c3edb64
https://agents.md
https://medium.com/google-cloud/using-open-telemetry-otlp-on-cloud-run-72cb8d36e1c4

### Setup Agent Engine Deployment with Terraform
https://medium.com/google-cloud/deploy-your-agent-engine-with-terraform-the-enterprise-way-f918becff0c8

### Register agent to Gemini Enterprise aka Agent Space

Placeholder Descriptions:

PROJECT_NUMBER: Your Google Cloud project number.
LOCATION: The location of your Discovery Engine instance (e.g., global).
ENGINE_ID: The ID of your Gemini Enterprise engine.
AGENT_NAME: A unique name for your agent.
AGENT_DISPLAY_NAME: The name that will be displayed in the Gemini Enterprise UI.
AGENT_DESCRIPTION: A brief description of your agent's capabilities.
AGENT_URL: The public URL of your deployed agent.

# IT Bug Assistant Agent Register command

jsonAgentCard: {"capabilities":{"streaming":true},"defaultInputModes":["text","text/plain"],"defaultOutputModes":["text","text/plain"],"description":"An agent to help users with bug tickets, including searching, creating, and updating them.","name":"IT Bug Assistant Agent","preferredTransport":"JSONRPC","protocolVersion":"0.3.0","skills":[{"description":"Assists in triaging and debugging software issues by searching, creating, and updating bug tickets.","examples":["Create a new ticket for a login issue.","Search for tickets related to 'database connection error'"],"id":"bug_triage_assistant","name":"Bug Triage Assistant","tags":["bug-tracking","triage"]}],"url":"https://adk-a2a-agent-bug-assist-803095609412.us-central1.run.app","version":"1.0.0"}

sample of the result of transformed jsonAgentCard with escaped json String:

 "{\"provider\":{\"organization\":\"<PROVIDER_ORGANIZATON>\",\"url\":\"AGENT_URL\"},\"name\":\"it_bug_assistant_agent\",\"description\":\"AGENT_DESCRIPTION\",\"capabilities\":{},\"defaultInputModes\":[\"text/plain\"],\"defaultOutputModes\":[\"text/plain\"],\"skills\":[{\"description\":\"Chat with the Gemini agent.\",\"examples\":[\"Hello, world!\"],\"id\":\"chat\",\"name\":\"Chat Skill\",\"tags\":[\"chat\"]}],\"version\":\"1.0.0\"}"

```bash
curl -X POST \
-H "Authorization: Bearer $(gcloud auth print-access-token)" \
-H "Content-Type: application/json" \
https://discoveryengine.googleapis.com/v1alpha/projects/genai-apps-25/locations/global/collections/default_collection/engines/gemini-enterprise-17628189_1762818964034/assistants/default_assistant/agents -d \
'{
  "name": "adk-a2a-agent-bug-assist",
  "displayName": "Soft Micro Bug Agent",
  "description": "The Bug Assistant is a sample agent hosted on django designed to help IT Support and Software Developers triage, manage, and resolve software issues. This agent uses ADK Python, PostgreSQL database, Gemini, MCP server, RAG, and Google Search to assist IT in triaging.",
   "icon": {
    "content": "data:image/png;base64,iVBORw="
  },
  "a2aAgentDefinition": {
    "jsonAgentCard": "Replace_With_Your_Agent_Card_JSON"
  }
}'

```

Use the following shell scripts & .env for registration: 

[`Create a new .env file with .env.example before using the scripts below`](.env.example)

[`Register Deployed Agent Engine Agent to Gemini Enterprise`](register-agent-engine-to-agentspace.sh)

[`Register Deployed Cloud Run Agent to Gemini Enterprise`](register-agent-cr-to-agentspace.sh)

IAM Support for Agents Running on Cloud Run: When the agent is deployed on Cloud Run (when the AGENT_URL ends with "run.app"), Gemini Enterprise attempts IAM authentication when talking to the agent. For this to work, you should grant the "Cloud Run Invoker" role to the following principal in the project where Cloud Run is running:

service-PROJECT_NUMBER@gcp-sa-discoveryengine.iam.gserviceaccount.com
