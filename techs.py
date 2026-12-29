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


# "Our investors include Matt Klein (Creator of Envoy)" says nothing about the job.
A_PERSON = re.compile(r"\b(?:creators?|co-?creators?|founders?|co-?founders?|inventors?|authors?) of (?:the )?(?:apache )?$", re.I)
EXAMPLE = re.compile(r"\bsuch as\b|\bfor example\b|(?<=s) like\b|\bnice[- ]to[- ]have|\bbonus\b|\ba plus\b", re.I)
SHORT_FOR = re.compile(r"\b(?:e\. ?g|z\. ?B)\b\.?|\beg\b\.?", re.I)       # its full stop does not end the sentence
OR_SIMILAR = re.compile(r"\bor (?:similar|equivalent|comparable|other)", re.I)
OPTIONAL = re.compile(r"\bnice[- ]to[- ]have|\bbonus\b|\ba plus\b|\bvon Vorteil\b", re.I)
SENTENCE = re.compile(r"[.!?;]\s|\n")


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
    """Where the text names the technology: [(start, end)], without the places that only describe a person."""
    found = {m.span() for m in tech["clear"].finditer(text)} if tech["clear"] else set()
    for m in tech["rx"].finditer(text):
        near = text[max(0, m.start() - WINDOW):m.start()] + " \u00a7 " + text[m.end():m.end() + WINDOW]
        if tech["ctx"] is None or tech["ctx"].search(near):
            found.add(m.span())
    return sorted(s for s in found if not A_PERSON.search(text[max(0, s[0] - 40):s[0]]))


def level(spans, title_end, text):
    """How much the job is about a technology: 3 in the title, 2 named several times, 1 named once,
    0 only as an example or a nice-to-have ("a proxy such as Nginx or Envoy")."""
    if spans[0][0] < title_end:
        return 3
    firm, times, last = 0, 0, -9
    for start, end in spans:
        before = SENTENCE.split(SHORT_FOR.sub(" such as ", text[max(0, start - 120):start]))[-1]
        after = SENTENCE.split(text[end:end + 80])[0]
        times += start > last
        firm += not (EXAMPLE.search(before) or OR_SIMILAR.search(after) or OPTIONAL.search(after.split(",")[0])
                     or under_optional(text, start))
        last = end + 3          # "Envoy (Envoy Proxy)" is one mention
    return 0 if not firm else 2 if times > 1 else 1


def under_optional(text, start):
    """Is this a line of a list headed "Nice to have"?"""
    for line in reversed(text[max(0, start - 900):start].split("\n")[1:-1]):
        line = line.strip()
        if line and len(line) < 60 and line[0] not in "-•*·" and (line.endswith(":") or OPTIONAL.search(line)):
            return bool(OPTIONAL.search(line))
    return False


def levels(techs, title, text):
    """{slug: level} for every technology the ad names."""
    whole = title + "\n" + text
    found = ((t["slug"], mentions(t, whole)) for t in techs)
    return {slug: level(spans, len(title), whole) for slug, spans in found if spans}


def find(techs, text):
    return list(levels(techs, "", text))
