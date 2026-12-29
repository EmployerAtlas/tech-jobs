"""The technologies the board knows: name, address (slug) and the rule that finds each one in an ad."""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOW = 150            # an ambiguous name counts only when a context word stands this close
SLUGS = {"Model Context Protocol (MCP)": "mcp", "Agent2Agent (A2A)": "a2a", "C++": "cpp", "C#": "csharp",
         ".NET": "dotnet", "ASP.NET Core": "aspnet-core", "AWS": "aws", "Microsoft Azure": "azure",
         "Node.js": "nodejs", "Next.js": "nextjs", "Vue.js": "vue", "Three.js": "threejs",
         "Apache Spark": "spark", "Apache Kafka": "kafka", "Apache Airflow": "airflow", "Apache Flink": "flink",
         "Apache Iceberg": "iceberg", "Apache Hudi": "hudi", "Apache Hadoop": "hadoop", "Apache Hive": "hive",
         "Apache NiFi": "nifi", "Apache Beam": "beam", "Apache Pulsar": "pulsar", "Apache Superset": "superset",
         "Apache Cassandra": "cassandra", "Apache Druid": "druid", "Apache Pinot": "pinot",
         "HashiCorp Vault": "vault", "OpenAI Codex": "codex", "LLVM / MLIR": "llvm", "shadcn/ui": "shadcn-ui",
         "Ruby on Rails": "rails", "Tailwind CSS": "tailwind", "Triton Inference Server": "triton",
         "NVIDIA Dynamo": "nvidia-dynamo", "Continue.dev": "continue-dev", "llama.cpp": "llama-cpp",
         "Amazon Redshift": "redshift", "Amazon Bedrock": "bedrock", "Oracle Database": "oracle",
         "Unreal Engine": "unreal"}
ALIASES = {"k8s": "kubernetes", "postgres": "postgresql", "golang": "go", "node": "nodejs", "node-js": "nodejs",
           "reactjs": "react", "react-js": "react", "vuejs": "vue", "vue-js": "vue", "next-js": "nextjs",
           "js": "javascript", "ts": "typescript", "gcp": "google-cloud", "microsoft-azure": "azure",
           "amazon-web-services": "aws", "model-context-protocol": "mcp", "c-sharp": "csharp", "c++": "cpp",
           "c#": "csharp", ".net": "dotnet", "net": "dotnet", "otel": "opentelemetry", "tf": "terraform",
           "apache-kafka": "kafka", "apache-spark": "spark", "pyspark": "spark", "apache-airflow": "airflow",
           "sklearn": "scikit-learn", "ruby-on-rails": "rails", "copilot": "github-copilot", "mongo": "mongodb",
           "elastic": "elasticsearch", "powerbi": "power-bi", "argocd": "argo-cd", "springboot": "spring-boot",
           "tailwindcss": "tailwind", "openai-codex": "codex", "claude": "claude-code",
           "lang-chain": "langchain", "lang-graph": "langgraph", "agent2agent": "a2a", "huggingface": "hugging-face",
           "node.js": "nodejs", "next.js": "nextjs", "vue.js": "vue", "react.js": "react"}


# Full names that can only mean the technology: these need no context word.
CLEAR = {"mcp": r"model context protocol", "a2a": r"\bagent2agent\b", "google-adk": r"\bgoogle('s)? (adk|agent development kit)\b",
         "nvidia-dynamo": r"nvidia dynamo", "ray": r"\bray (serve|train|tune)\b", "chroma": r"\bchroma ?db\b",
         "spark": r"\bpyspark\b|\bapache spark\b", "airflow": r"\bapache airflow\b", "iceberg": r"\bapache iceberg\b",
         "hive": r"\bapache hive\b", "pulsar": r"\bapache pulsar\b", "pinot": r"\bapache pinot\b", "dlt": r"\bdlthub\b",
         "opentofu": r"\bopentofu\b", "flux-cd": r"\bflux ?cd\b", "open-policy-agent": r"\bopen policy agent\b",
         "vault": r"\bhashicorp vault\b", "react": r"\breact(\.js|js)\b", "express": r"\bexpress\.?js\b",
         "go": r"\bgo ?lang\b", "swift": r"\bswiftui\b", "electron": r"\belectron\.?js\b"}


def slug_of(name):
    return SLUGS.get(name) or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _split(s):
    """Split on | outside brackets."""
    out, depth, cur, i = [], 0, "", 0
    while i < len(s):
        ch = s[i]
        if ch == "\\":
            cur += s[i:i + 2]
            i += 2
            continue
        depth += (ch in "([") - (ch in ")]")
        if ch == "|" and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    return out + [cur]


def load(path=HERE / "technologies.txt"):
    techs = []
    for line in Path(path).read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        repo, name, category, rest = line.split("|", 3)
        patterns, context = [], []
        for part in _split(rest)[:-1]:
            if not context and part.startswith(("\\b", "(?i")):
                patterns.append(re.sub(r"^\(\?i\)(.*)$", r"(?i:\1)", part))
            elif part:
                context.append(part)
        assert patterns, line
        techs.append({"name": name, "slug": slug_of(name), "cat": category, "rx": re.compile("|".join(patterns)),
                      "ctx": re.compile("|".join(context), re.I) if context else None,
                      "clear": re.compile(CLEAR[slug_of(name)], re.I) if slug_of(name) in CLEAR else None})
    slugs = [t["slug"] for t in techs]
    assert len(set(slugs)) == len(slugs), "two technologies share one address"
    assert set(CLEAR) <= set(slugs)
    assert not set(ALIASES) & set(slugs), set(ALIASES) & set(slugs)
    assert set(ALIASES.values()) <= set(slugs), set(ALIASES.values()) - set(slugs)
    return techs


def mentions(tech, text):
    if tech["clear"] and tech["clear"].search(text):
        return True
    for m in tech["rx"].finditer(text):
        if tech["ctx"] is None:
            return True
        near = text[max(0, m.start() - WINDOW):m.start()] + " \u00a7 " + text[m.end():m.end() + WINDOW]
        if tech["ctx"].search(near):
            return True
    return False


def find(techs, text):
    return [t["slug"] for t in techs if mentions(t, text)]
