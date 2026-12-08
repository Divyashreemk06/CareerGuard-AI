import re
from urllib.parse import urlsplit

from app.schemas.profile import _validate_optional_http_url, _validate_optional_phone
from app.schemas.resume import (
    ExtractionStatus,
    ParsedCertificationEntry,
    ParsedEducationEntry,
    ParsedExperienceEntry,
    ParsedPersonalInfo,
    ParsedProfileAutofill,
    ParsedProjectEntry,
    ParsedResumeSchema,
    ParsedSkillsInfo,
)

# --- Security & Privacy Redaction Patterns (Phase 5) ---
_SENSITIVE_LINE_RE = re.compile(
    r"\b(?:aadhaar|aadhar|uidai|pan\s*(?:card|number|no\.?)?|ifsc|bank\s*(?:account|a/c|details)|"
    r"account\s*(?:number|no\.?)|a/c\s*(?:no\.?|number)|credit\s*card|debit\s*card|"
    r"cvv|atm\s*pin|password|passcode|api[_\s]?key|secret[_\s]?key|access[_\s]?token|otp)\b",
    re.IGNORECASE,
)
_AADHAAR_INLINE_RE = re.compile(r"\b\d{4}[\s-]\d{4}[\s-]\d{4}\b")
_PAN_INLINE_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_CARD_INLINE_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")

# --- Contact & URL Regexes ---
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in/[A-Za-z0-9._~/%-]+|github\.com/[A-Za-z0-9._-]+)"
    r"|https?://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/[^\s,;|)\]]*)?",
    re.IGNORECASE,
)
_PHONE_CANDIDATE_RE = re.compile(r"(?:\+?\d[\d\s\-()]{6,18}\d)")

# --- Section Headers ---
_SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "objective": (
        "career objective",
        "objective",
        "professional summary",
        "summary",
        "profile summary",
        "about me",
    ),
    "education": (
        "education",
        "educational background",
        "academic background",
        "academic qualifications",
        "qualifications",
    ),
    "skills": (
        "technical skills",
        "skills",
        "core competencies",
        "key skills",
        "skills & technologies",
        "technologies",
    ),
    "experience": (
        "work experience",
        "experience",
        "professional experience",
        "employment history",
        "internships",
        "internship experience",
    ),
    "projects": (
        "projects",
        "academic projects",
        "personal projects",
        "key projects",
        "project experience",
    ),
    "certifications": (
        "certifications",
        "certificates",
        "licenses & certifications",
        "courses & certifications",
        "training & certifications",
    ),
    "interests": (
        "career interests",
        "areas of interest",
        "interests",
    ),
    "achievements": (
        "achievements",
        "honors & awards",
        "awards",
    ),
    "personal": (
        "personal details",
        "personal information",
    ),
}

_NOISE_TOP_WORDS = frozenset(
    {
        "resume",
        "curriculum vitae",
        "cv",
        "profile",
        "portfolio",
        "biodata",
        "bio-data",
    }
)

# --- Skill Taxonomy ---
_SKILL_TAXONOMY: dict[str, dict[str, str]] = {
    "programming_languages": {
        "python": "Python",
        "java": "Java",
        "javascript": "JavaScript",
        "typescript": "TypeScript",
        "c": "C",
        "c++": "C++",
        "c#": "C#",
        "go": "Go",
        "golang": "Go",
        "rust": "Rust",
        "sql": "SQL",
        "kotlin": "Kotlin",
        "swift": "Swift",
        "php": "PHP",
        "ruby": "Ruby",
        "r": "R",
        "scala": "Scala",
        "dart": "Dart",
        "html": "HTML",
        "html5": "HTML",
        "css": "CSS",
        "css3": "CSS",
        "bash": "Bash",
        "shell": "Shell",
    },
    "frameworks": {
        "react": "React",
        "reactjs": "React",
        "react.js": "React",
        "next.js": "Next.js",
        "nextjs": "Next.js",
        "vue": "Vue.js",
        "vue.js": "Vue.js",
        "angular": "Angular",
        "fastapi": "FastAPI",
        "django": "Django",
        "flask": "Flask",
        "spring": "Spring",
        "spring boot": "Spring Boot",
        "express": "Express.js",
        "express.js": "Express.js",
        "node.js": "Node.js",
        "nodejs": "Node.js",
        "tailwind": "Tailwind CSS",
        "tailwind css": "Tailwind CSS",
        "bootstrap": "Bootstrap",
        "pytorch": "PyTorch",
        "tensorflow": "TensorFlow",
        "scikit-learn": "Scikit-learn",
        "sklearn": "Scikit-learn",
        "pandas": "Pandas",
        "numpy": "NumPy",
        "flutter": "Flutter",
        "react native": "React Native",
        ".net": ".NET",
        "graphql": "GraphQL",
    },
    "databases": {
        "postgresql": "PostgreSQL",
        "postgres": "PostgreSQL",
        "mysql": "MySQL",
        "sqlite": "SQLite",
        "mongodb": "MongoDB",
        "redis": "Redis",
        "supabase": "Supabase",
        "firebase": "Firebase",
        "oracle": "Oracle",
        "dynamodb": "DynamoDB",
        "mariadb": "MariaDB",
        "cassandra": "Cassandra",
        "elasticsearch": "Elasticsearch",
    },
    "development_tools": {
        "git": "Git",
        "github": "GitHub",
        "gitlab": "GitLab",
        "docker": "Docker",
        "kubernetes": "Kubernetes",
        "k8s": "Kubernetes",
        "vs code": "VS Code",
        "vscode": "VS Code",
        "postman": "Postman",
        "linux": "Linux",
        "jira": "Jira",
        "ci/cd": "CI/CD",
        "github actions": "GitHub Actions",
        "jenkins": "Jenkins",
        "vite": "Vite",
        "webpack": "Webpack",
        "pytest": "Pytest",
        "jest": "Jest",
        "vitest": "Vitest",
        "figma": "Figma",
        "jupyter": "Jupyter",
    },
    "cloud_platforms": {
        "aws": "AWS",
        "amazon web services": "AWS",
        "azure": "Azure",
        "microsoft azure": "Azure",
        "gcp": "GCP",
        "google cloud": "Google Cloud",
        "google cloud platform": "Google Cloud",
        "vercel": "Vercel",
        "netlify": "Netlify",
        "heroku": "Heroku",
        "render": "Render",
        "cloudflare": "Cloudflare",
        "digitalocean": "DigitalOcean",
    },
}

_COMPETENCY_TAXONOMY: dict[str, str] = {
    "rest api": "REST APIs",
    "rest apis": "REST APIs",
    "restful api": "REST APIs",
    "restful apis": "REST APIs",
    "microservices": "Microservices",
    "data structures": "Data Structures",
    "algorithms": "Algorithms",
    "machine learning": "Machine Learning",
    "deep learning": "Deep Learning",
    "natural language processing": "Natural Language Processing",
    "nlp": "Natural Language Processing",
    "computer vision": "Computer Vision",
    "unit testing": "Unit Testing",
    "integration testing": "Integration Testing",
    "system design": "System Design",
    "object-oriented programming": "Object-Oriented Programming",
    "oop": "Object-Oriented Programming",
    "responsive design": "Responsive Design",
    "database design": "Database Design",
    "version control": "Version Control",
    "cloud computing": "Cloud Computing",
    "api security": "API Security",
    "role-based access control": "Role-Based Access Control",
    "rbac": "Role-Based Access Control",
    "webrtc": "WebRTC",
    "agile": "Agile",
    "scrum": "Scrum",
    "data analysis": "Data Analysis",
    "feature engineering": "Feature Engineering",
    "full-stack development": "Full-Stack Development",
    "full stack development": "Full-Stack Development",
    "backend development": "Backend Development",
    "frontend development": "Frontend Development",
    "devops": "DevOps",
    "jwt": "JWT Authentication",
    "oauth": "OAuth",
    "tf-idf": "TF-IDF",
}

_ALL_TECH_MAP: dict[str, tuple[str, str]] = {
    alias: (cat, canonical)
    for cat, mapping in _SKILL_TAXONOMY.items()
    for alias, canonical in mapping.items()
}

_DEGREE_RE = re.compile(
    r"\b(?:B\.?\s*Tech|B\.?\s*E\.?|Bachelor\s+of\s+(?:Engineering|Technology|Science|Computer\s+Applications)|"
    r"M\.?\s*Tech|M\.?\s*E\.?|Master\s+of\s+(?:Engineering|Technology|Science|Computer\s+Applications|Business\s+Administration)|"
    r"B\.?\s*Sc|M\.?\s*Sc|BCA|MCA|MBA|BBA|Ph\.?\s*D|Diploma|PUC|XII|12th|HSC|SSLC)\b",
    re.IGNORECASE,
)
_INSTITUTION_RE = re.compile(
    r"\b(?:University|Institute|College|School|Academy|IIT|NIT|IIIT|BITS|VIT|SRM|RVCE|BMSCE|PES)\b",
    re.IGNORECASE,
)
_CGPA_RE = re.compile(
    r"(?:\b(?:CGPA|GPA|SGPA)\s*[:\-]?\s*(\d{1,2}(?:\.\d{1,2})?(?:\s*/\s*(?:10|4(?:\.0)?))?)"
    r"|(\d{1,2}(?:\.\d{1,2})?)\s*(?:CGPA|GPA)\b"
    r"|(\d{2,3}(?:\.\d{1,2})?\s*%))",
    re.IGNORECASE,
)
_YEAR_RANGE_RE = re.compile(
    r"\b((?:19|20)\d{2})\s*(?:[-–—to]+)\s*((?:19|20)\d{2}|Present|Current|Ongoing|Expected)\b",
    re.IGNORECASE,
)
_DATE_SPAN_RE = re.compile(
    r"\b((?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+)?(?:19|20)\d{2})\s*"
    r"(?:[-–—to]+)\s*"
    r"((?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+)?(?:19|20)\d{2}|Present|Current|Ongoing)\b",
    re.IGNORECASE,
)
_SINGLE_YEAR_RE = re.compile(r"\b(19[89]\d|20[0-3]\d)\b")
_ROLE_HINT_RE = re.compile(
    r"\b(?:Intern|Engineer|Developer|Analyst|Architect|Scientist|Manager|Consultant|"
    r"Trainee|Associate|Specialist|Researcher|Lead|Coordinator|Assistant|Programmer)\b",
    re.IGNORECASE,
)
_ACHIEVEMENT_HINT_RE = re.compile(
    r"\b(?:achiev|improv|reduc|increas|boost|cut|optimiz|won|award|top|rank|1st|2nd|3rd|gold|finalist|launched|built\s+\d+)\b|\d+\s*%",
    re.IGNORECASE,
)
_KNOWN_LOCATIONS_RE = re.compile(
    r"\b(?:Bengaluru|Bangalore|Mumbai|Pune|Hyderabad|Chennai|Delhi|New Delhi|Noida|Gurugram|Gurgaon|"
    r"Kolkata|Ahmedabad|Jaipur|Kochi|Chandigarh|Mysuru|Mysore|Coimbatore|Indore|Bhubaneswar|"
    r"India|Remote|San Francisco|New York|Seattle|Austin|London|Toronto|Singapore)\b",
    re.IGNORECASE,
)


def _scrub_sensitive_lines(raw_text: str) -> list[str]:
    """Normalize text into clean lines while redacting Aadhaar/PAN/bank/card/secrets."""
    clean_lines: list[str] = []
    for raw_line in raw_text.replace("\x00", "").splitlines():
        line = " ".join(raw_line.replace("\u00a0", " ").split()).strip()
        if not line:
            continue
        if _SENSITIVE_LINE_RE.search(line):
            continue
        line = _AADHAAR_INLINE_RE.sub("", line)
        line = _PAN_INLINE_RE.sub("", line)
        line = _CARD_INLINE_RE.sub("", line)
        line = " ".join(line.split()).strip(" |-,;")
        if line:
            clean_lines.append(line)
    return clean_lines


def _detect_section(line: str) -> str | None:
    stripped = re.sub(r"^[\-\*•▪●]+\s*", "", line).strip().rstrip(":").strip()
    if not stripped or len(stripped) > 48 or len(stripped.split()) > 5:
        return None
    normalized = re.sub(r"\s+", " ", stripped.lower())
    for canonical, aliases in _SECTION_ALIASES.items():
        if normalized in aliases:
            return canonical
    return None


def _split_sections(lines: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    header_lines: list[str] = []
    sections: dict[str, list[str]] = {}
    current_section: str | None = None

    for line in lines:
        detected = _detect_section(line)
        if detected is not None:
            current_section = detected
            sections.setdefault(current_section, [])
            continue
        if current_section is None:
            header_lines.append(line)
        else:
            sections[current_section].append(line)

    return header_lines, sections


def _normalize_url(raw_url: str) -> str | None:
    candidate = raw_url.strip().rstrip(".,;)]}")
    if not candidate.lower().startswith(("http://", "https://")):
        candidate = f"https://{candidate}"
    try:
        return _validate_optional_http_url(candidate)
    except ValueError:
        return None


def _extract_personal_info(
    header_lines: list[str],
    personal_lines: list[str],
    all_lines: list[str],
) -> tuple[ParsedPersonalInfo, dict[str, str | None]]:
    top_block = header_lines[:10] + personal_lines[:10]
    top_text = "\n".join(top_block)
    full_text = "\n".join(all_lines)

    # Full name
    full_name: str | None = None
    for line in top_block:
        name_label = re.match(r"^(?:full\s+)?name\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if name_label:
            cand = name_label.group(1).strip()
            if 2 <= len(cand) <= 100 and not _EMAIL_RE.search(cand):
                full_name = cand
                break
    if full_name is None:
        for line in header_lines[:5]:
            lower = line.lower()
            if lower in _NOISE_TOP_WORDS:
                continue
            if _EMAIL_RE.search(line) or _URL_RE.search(line) or _PHONE_CANDIDATE_RE.search(line):
                continue
            # Split out pipe/bullet suffixes if name shares top line with role/location
            first_segment = re.split(r"\s*[|•]\s*", line)[0].strip()
            words = first_segment.split()
            if 1 <= len(words) <= 5 and all(re.match(r"^[A-Za-z][A-Za-z.'-]*$", w) for w in words):
                if first_segment.lower() not in _NOISE_TOP_WORDS and not _ROLE_HINT_RE.search(first_segment):
                    full_name = first_segment[:100]
                    break

    # Email
    email_match = _EMAIL_RE.search(top_text) or _EMAIL_RE.search(full_text)
    email = email_match.group(0) if email_match else None

    # Phone
    phone_number: str | None = None
    for text_scope in (top_text, full_text):
        for match in _PHONE_CANDIDATE_RE.finditer(text_scope):
            candidate = match.group(0).strip()
            # Skip date spans like "2022 - 2026"
            if re.match(r"^(?:19|20)\d{2}\s*[-–—]\s*(?:19|20)\d{2}$", candidate):
                continue
            try:
                validated = _validate_optional_phone(candidate)
                if validated:
                    phone_number = validated
                    break
            except ValueError:
                continue
        if phone_number:
            break

    # URLs (LinkedIn, GitHub, Portfolio)
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None

    for text_scope in (top_text, full_text):
        for match in _URL_RE.finditer(text_scope):
            normalized = _normalize_url(match.group(0))
            if not normalized:
                continue
            host = urlsplit(normalized).netloc.lower()
            if "linkedin.com" in host and linkedin_url is None:
                linkedin_url = normalized
            elif "github.com" in host and github_url is None:
                # Prefer profile root over deep repo link for personal github_url
                path_parts = [p for p in urlsplit(normalized).path.split("/") if p]
                if len(path_parts) == 1:
                    github_url = normalized
                elif github_url is None and text_scope is top_text:
                    github_url = f"https://github.com/{path_parts[0]}"
            elif (
                "linkedin.com" not in host
                and "github.com" not in host
                and text_scope is top_text
                and portfolio_url is None
            ):
                portfolio_url = normalized

    # Location
    location: str | None = None
    for line in top_block:
        loc_label = re.match(r"^(?:location|address|city|based\s+in)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if loc_label:
            location = loc_label.group(1).strip()[:200]
            break
    if location is None:
        for line in top_block:
            segments = re.split(r"\s*[|•]\s*", line)
            for seg in segments:
                cleaned = seg.strip()
                if (
                    _KNOWN_LOCATIONS_RE.search(cleaned)
                    and not _EMAIL_RE.search(cleaned)
                    and not _URL_RE.search(cleaned)
                    and cleaned != full_name
                ):
                    location = cleaned[:200]
                    break
            if location:
                break

    # Explicit academic metadata if labeled (USN, Academic Year, Semester)
    extras: dict[str, str | None] = {"usn": None, "academic_year": None, "semester": None}
    for line in all_lines:
        if extras["usn"] is None:
            m_usn = re.search(r"\b(?:USN|Reg(?:istration)?\s*No\.?|Roll\s*No\.?)\s*[:\-]\s*([A-Za-z0-9\-/]{4,40})", line, re.IGNORECASE)
            if m_usn:
                extras["usn"] = m_usn.group(1).strip()[:60]
        if extras["academic_year"] is None:
            m_yr = re.search(r"\b(?:Academic\s+Year|Year\s+of\s+Study)\s*[:\-]\s*([^|,\n]{2,40})", line, re.IGNORECASE)
            if m_yr:
                extras["academic_year"] = m_yr.group(1).strip()[:40]
        if extras["semester"] is None:
            m_sem = re.search(r"\bSemester\s*[:\-]\s*([^|,\n]{1,40})", line, re.IGNORECASE)
            if m_sem:
                extras["semester"] = m_sem.group(1).strip()[:40]

    return (
        ParsedPersonalInfo(
            full_name=full_name,
            email=email,
            phone_number=phone_number,
            location=location,
            linkedin_url=linkedin_url,
            github_url=github_url,
            portfolio_url=portfolio_url,
        ),
        extras,
    )


def _extract_education(lines: list[str]) -> list[ParsedEducationEntry]:
    if not lines:
        return []

    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        starts_new = bool(_DEGREE_RE.search(line) or _INSTITUTION_RE.search(line))
        if starts_new and current:
            # Merge degree + institution if adjacent lines belong to the same entry
            cur_text = " ".join(current)
            has_deg = bool(_DEGREE_RE.search(cur_text))
            has_inst = bool(_INSTITUTION_RE.search(cur_text))
            line_is_comp = (_INSTITUTION_RE.search(line) and has_deg and not has_inst) or (
                _DEGREE_RE.search(line) and has_inst and not has_deg
            )
            if not line_is_comp:
                blocks.append(current)
                current = [line]
                continue
        current.append(line)
    if current:
        blocks.append(current)

    entries: list[ParsedEducationEntry] = []
    for block in blocks:
        joined = " | ".join(block)
        degree: str | None = None
        specialization: str | None = None
        institution_name: str | None = None
        graduation_year: int | None = None
        cgpa_or_percentage: str | None = None

        deg_match = _DEGREE_RE.search(joined)
        if deg_match:
            degree = deg_match.group(0).strip()
            # Look for specialization immediately after degree ("B.Tech in Computer Science", "B.E. - AI & ML")
            after = joined[deg_match.end() :]
            spec_match = re.match(
                r"^\s*(?:in|of|-|–|,|\()?[\s]*([A-Za-z&/\s]{3,80})",
                after,
            )
            if spec_match:
                spec_cand = re.split(r"\s*(?:\||@|\bat\b|\bfrom\b|\(|,|CGPA|GPA|\d{4})", spec_match.group(1), flags=re.IGNORECASE)[0].strip(" )-,:")
                if spec_cand and not _INSTITUTION_RE.search(spec_cand) and len(spec_cand) >= 2:
                    specialization = spec_cand[:120]

        for line in block:
            if institution_name is None and _INSTITUTION_RE.search(line):
                inst_clean = re.split(r"\s*[|•]\s*|\s*\b(?:19|20)\d{2}\b|\s*\bCGPA\b|\s*\bGPA\b", line, flags=re.IGNORECASE)[0].strip(" ,-|")
                if deg_match and inst_clean.lower().startswith(deg_match.group(0).lower()):
                    # Institution may appear after "at" / "," on the same line
                    parts = re.split(r"\s*(?:,|\bat\b|\bfrom\b)\s*", inst_clean, flags=re.IGNORECASE)
                    for part in reversed(parts):
                        if _INSTITUTION_RE.search(part):
                            inst_clean = part.strip()
                            break
                if inst_clean:
                    institution_name = inst_clean[:200]

        cgpa_match = _CGPA_RE.search(joined)
        if cgpa_match:
            raw_cgpa = next((g for g in cgpa_match.groups() if g), None)
            if raw_cgpa:
                cgpa_or_percentage = raw_cgpa.strip()
                if "cgpa" in cgpa_match.group(0).lower() and "/" not in cgpa_or_percentage and "%" not in cgpa_or_percentage:
                    cgpa_or_percentage = f"{cgpa_or_percentage} CGPA"

        yr_range = _YEAR_RANGE_RE.search(joined)
        if yr_range:
            end_str = yr_range.group(2)
            if end_str.isdigit():
                yr = int(end_str)
                if 1980 <= yr <= 2035:
                    graduation_year = yr
        if graduation_year is None:
            years = [int(y) for y in _SINGLE_YEAR_RE.findall(joined) if 1980 <= int(y) <= 2035]
            if years:
                graduation_year = max(years)

        if any((institution_name, degree, specialization, graduation_year, cgpa_or_percentage)):
            entries.append(
                ParsedEducationEntry(
                    institution_name=institution_name,
                    degree=degree,
                    specialization=specialization,
                    graduation_year=graduation_year,
                    cgpa_or_percentage=cgpa_or_percentage,
                )
            )
    return entries


def _dedupe_add(target: list[str], value: str) -> None:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 60:
        return
    if not any(existing.lower() == cleaned.lower() for existing in target):
        target.append(cleaned)


def _match_taxonomy_tokens(text_tokens: list[str], skills: ParsedSkillsInfo, keep_unmatched: bool) -> None:
    buckets = {
        "programming_languages": skills.programming_languages,
        "frameworks": skills.frameworks,
        "databases": skills.databases,
        "development_tools": skills.development_tools,
        "cloud_platforms": skills.cloud_platforms,
    }
    for token in text_tokens:
        cleaned = re.sub(r"^[\-\*•▪●]+\s*", "", token).strip(" .;")
        if not cleaned or len(cleaned) > 60:
            continue
        key = cleaned.lower()
        if key in _ALL_TECH_MAP:
            cat, canonical = _ALL_TECH_MAP[key]
            _dedupe_add(buckets[cat], canonical)
        elif keep_unmatched and 2 <= len(cleaned) <= 45 and not re.match(r"^\d+$", cleaned):
            _dedupe_add(skills.other_skills, cleaned)


def _extract_skills(skills_lines: list[str], all_lines: list[str]) -> ParsedSkillsInfo:
    skills = ParsedSkillsInfo()

    for line in skills_lines:
        # Handle labeled rows like "Languages: Python, SQL | Cloud: AWS"
        if ":" in line:
            label_part, rest = line.split(":", 1)
            label_lower = label_part.lower()
            raw_tokens = re.split(r"[,;|•]+", rest)
            if any(k in label_lower for k in ("language", "programming")):
                for tok in raw_tokens:
                    t = tok.strip()
                    if not t:
                        continue
                    key = t.lower()
                    if key in _SKILL_TAXONOMY["programming_languages"]:
                        _dedupe_add(skills.programming_languages, _SKILL_TAXONOMY["programming_languages"][key])
                    else:
                        _dedupe_add(skills.programming_languages, t)
                continue
            if "database" in label_lower:
                for tok in raw_tokens:
                    t = tok.strip()
                    if t:
                        canonical = _SKILL_TAXONOMY["databases"].get(t.lower(), t)
                        _dedupe_add(skills.databases, canonical)
                continue
            if "cloud" in label_lower:
                for tok in raw_tokens:
                    t = tok.strip()
                    if t:
                        canonical = _SKILL_TAXONOMY["cloud_platforms"].get(t.lower(), t)
                        _dedupe_add(skills.cloud_platforms, canonical)
                continue
            if "tool" in label_lower or "devops" in label_lower:
                for tok in raw_tokens:
                    t = tok.strip()
                    if t:
                        canonical = _SKILL_TAXONOMY["development_tools"].get(t.lower(), t)
                        _dedupe_add(skills.development_tools, canonical)
                continue
            if "framework" in label_lower or "librar" in label_lower:
                for tok in raw_tokens:
                    t = tok.strip()
                    if t:
                        canonical = _SKILL_TAXONOMY["frameworks"].get(t.lower(), t)
                        _dedupe_add(skills.frameworks, canonical)
                continue
            line = rest

        tokens = re.split(r"[,;|•]+", line)
        _match_taxonomy_tokens(tokens, skills, keep_unmatched=True)

    # Also scan full document strictly for known multi-char technical skills (excluding ambiguous 1-letter C/R unless explicit)
    full_text = " ".join(all_lines)
    for alias, (cat, canonical) in _ALL_TECH_MAP.items():
        if alias in {"c", "r"}:
            continue
        pattern = rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])"
        if re.search(pattern, full_text, re.IGNORECASE):
            target = getattr(skills, cat)
            _dedupe_add(target, canonical)

    return skills


def _is_bullet_line(line: str) -> bool:
    return bool(re.match(r"^(?:[\-\*•▪●]|\d+\.)\s+", line))


def _strip_bullet(line: str) -> str:
    return re.sub(r"^(?:[\-\*•▪●]|\d+\.)\s+", "", line).strip()


def _extract_experience(lines: list[str]) -> list[ParsedExperienceEntry]:
    if not lines:
        return []

    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        is_bullet = _is_bullet_line(line)
        has_date = bool(_DATE_SPAN_RE.search(line))
        looks_like_header = not is_bullet and (
            has_date or "|" in line or (" at " in line.lower() and len(line) < 100) or _ROLE_HINT_RE.search(line)
        )
        if looks_like_header and current and (any(_is_bullet_line(x) for x in current) or has_date):
            blocks.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        blocks.append(current)

    entries: list[ParsedExperienceEntry] = []
    for block in blocks:
        header_parts: list[str] = []
        responsibilities: list[str] = []
        achievements: list[str] = []

        for idx, line in enumerate(block):
            if _is_bullet_line(line) or (idx > 0 and not _DATE_SPAN_RE.search(line) and len(line) > 55):
                text = _strip_bullet(line)
                if _ACHIEVEMENT_HINT_RE.search(text):
                    achievements.append(text)
                else:
                    responsibilities.append(text)
            else:
                header_parts.append(line)

        header_text = " | ".join(header_parts)
        duration: str | None = None
        date_match = _DATE_SPAN_RE.search(header_text)
        if date_match:
            duration = date_match.group(0).strip()
            header_text = (header_text[: date_match.start()] + " " + header_text[date_match.end() :]).strip(" |-,")

        job_title: str | None = None
        company_name: str | None = None
        if " at " in header_text.lower():
            parts = re.split(r"\s+at\s+", header_text, maxsplit=1, flags=re.IGNORECASE)
            job_title = parts[0].strip(" |-,") or None
            company_name = parts[1].strip(" |-,") or None
        else:
            segs = [s.strip(" -,") for s in re.split(r"\s*[|—–]\s*", header_text) if s.strip(" -,")]
            if len(segs) >= 2:
                if _ROLE_HINT_RE.search(segs[1]) and not _ROLE_HINT_RE.search(segs[0]):
                    company_name, job_title = segs[0], segs[1]
                else:
                    job_title, company_name = segs[0], segs[1]
            elif len(segs) == 1:
                if _ROLE_HINT_RE.search(segs[0]):
                    job_title = segs[0]
                else:
                    company_name = segs[0]

        if any((company_name, job_title, duration, responsibilities, achievements)):
            entries.append(
                ParsedExperienceEntry(
                    company_name=company_name,
                    job_title=job_title,
                    duration=duration,
                    responsibilities=responsibilities,
                    achievements=achievements,
                )
            )
    return entries


def _extract_projects(lines: list[str]) -> list[ParsedProjectEntry]:
    if not lines:
        return []

    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        is_bullet = _is_bullet_line(line)
        is_meta = bool(re.match(r"^(?:tech(?:nologies)?|stack|tools|url|link|github)\s*[:\-]", line, re.IGNORECASE))
        if not is_bullet and not is_meta and current and (len(current) >= 2 or any(_is_bullet_line(x) for x in current)):
            blocks.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        blocks.append(current)

    projects: list[ParsedProjectEntry] = []
    for block in blocks:
        title_line = _strip_bullet(block[0])
        project_url: str | None = None
        techs: list[str] = []
        desc_parts: list[str] = []

        url_in_title = _URL_RE.search(title_line)
        if url_in_title:
            project_url = _normalize_url(url_in_title.group(0))
            title_line = (title_line[: url_in_title.start()] + title_line[url_in_title.end() :]).strip(" |-,()")

        if "|" in title_line:
            segs = [s.strip() for s in title_line.split("|") if s.strip()]
            project_name = segs[0][:150] if segs else None
            if len(segs) > 1:
                for tok in re.split(r"[,;]+", " ".join(segs[1:])):
                    t = tok.strip()
                    if t.lower() in _ALL_TECH_MAP:
                        _dedupe_add(techs, _ALL_TECH_MAP[t.lower()][1])
                    elif t:
                        _dedupe_add(techs, t)
        else:
            project_name = title_line[:150] if title_line else None

        for line in block[1:]:
            m_url = _URL_RE.search(line)
            if m_url and project_url is None:
                project_url = _normalize_url(m_url.group(0))
            m_tech = re.match(r"^(?:tech(?:nologies)?(?:\s+used)?|stack|tools)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
            if m_tech:
                for tok in re.split(r"[,;|•]+", m_tech.group(1)):
                    t = tok.strip()
                    if t.lower() in _ALL_TECH_MAP:
                        _dedupe_add(techs, _ALL_TECH_MAP[t.lower()][1])
                    elif t:
                        _dedupe_add(techs, t)
                continue
            cleaned = _strip_bullet(line)
            if cleaned and not cleaned.lower().startswith(("link:", "url:", "github:")):
                desc_parts.append(cleaned)

        # Scan description for known tech keywords
        joined_desc = " ".join(desc_parts)
        for alias, (_cat, canonical) in _ALL_TECH_MAP.items():
            if alias in {"c", "r"}:
                continue
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])", joined_desc, re.IGNORECASE):
                _dedupe_add(techs, canonical)

        if project_name or desc_parts:
            projects.append(
                ParsedProjectEntry(
                    project_name=project_name,
                    description=joined_desc or None,
                    technologies_used=techs,
                    project_url=project_url,
                )
            )
    return projects


def _extract_certifications(lines: list[str]) -> list[ParsedCertificationEntry]:
    certs: list[ParsedCertificationEntry] = []
    for raw in lines:
        line = _strip_bullet(raw)
        if not line:
            continue
        completion_date: str | None = None
        m_date = re.search(
            r"\b((?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+)?(?:19|20)\d{2})\b",
            line,
            re.IGNORECASE,
        )
        if m_date:
            completion_date = m_date.group(1).strip()
            line_no_date = (line[: m_date.start()] + line[m_date.end() :]).strip(" |-,()")
        else:
            line_no_date = line

        parts = [p.strip() for p in re.split(r"\s*(?:\||–|—|\s+by\s+|\s+-\s+)\s*", line_no_date, flags=re.IGNORECASE) if p.strip()]
        if len(parts) >= 2:
            cert_name = parts[0]
            issuer = parts[1]
        else:
            cert_name = line_no_date.strip() or None
            issuer = None

        if cert_name:
            certs.append(
                ParsedCertificationEntry(
                    certification_name=cert_name[:150],
                    issuing_organization=issuer[:120] if issuer else None,
                    completion_date=completion_date,
                )
            )
    return certs


class ResumeParser:
    """Deterministic privacy-preserving parser mapping extracted resume text into structured JSON."""

    @classmethod
    def parse(
        cls,
        raw_text: str | None,
        extraction_status: ExtractionStatus = ExtractionStatus.COMPLETED,
    ) -> ParsedResumeSchema:
        if extraction_status == ExtractionStatus.SCANNED_OR_EMPTY or not (raw_text or "").strip():
            return ParsedResumeSchema(
                requires_ocr=True,
                unidentified_fields=[
                    "full_name",
                    "phone_number",
                    "education",
                    "technical_skills",
                    "work_experience",
                    "projects",
                    "certifications",
                ],
                parsing_notes=[
                    "No selectable text was found in this resume. If this is a scanned/image-only PDF, upload a text-based PDF or DOCX (OCR is not enabled)."
                ],
            )

        clean_lines = _scrub_sensitive_lines(raw_text)
        header_lines, sections = _split_sections(clean_lines)

        personal_info, extras = _extract_personal_info(
            header_lines,
            sections.get("personal", []),
            clean_lines,
        )
        education = _extract_education(sections.get("education", []))
        skills = _extract_skills(sections.get("skills", []), clean_lines)
        work_experience = _extract_experience(sections.get("experience", []))
        projects = _extract_projects(sections.get("projects", []))
        certifications = _extract_certifications(sections.get("certifications", []))

        objective_lines = sections.get("objective", [])
        career_objective = (
            " ".join(_strip_bullet(l) for l in objective_lines).strip()[:1000]
            if objective_lines
            else None
        ) or None

        interests: list[str] = []
        for line in sections.get("interests", []):
            for tok in re.split(r"[,;|•]+", _strip_bullet(line)):
                _dedupe_add(interests, tok)

        # Build merged profile autofill mapping (never includes email, role, or sensitive PII)
        primary_edu = education[0] if education else None
        merged_tech: list[str] = []
        for group in (
            skills.frameworks,
            skills.databases,
            skills.development_tools,
            skills.cloud_platforms,
            skills.other_skills,
        ):
            for item in group:
                _dedupe_add(merged_tech, item)

        autofill = ParsedProfileAutofill(
            full_name=personal_info.full_name,
            phone_number=personal_info.phone_number,
            college_name=primary_edu.institution_name[:200] if primary_edu and primary_edu.institution_name else None,
            degree=primary_edu.degree[:120] if primary_edu and primary_edu.degree else None,
            department=primary_edu.specialization[:120] if primary_edu and primary_edu.specialization else None,
            academic_year=extras.get("academic_year"),
            semester=extras.get("semester"),
            usn=extras.get("usn"),
            graduation_year=primary_edu.graduation_year if primary_edu else None,
            career_objective=career_objective,
            career_interests=interests[:30],
            technical_skills=merged_tech[:30],
            programming_languages=skills.programming_languages[:30],
            specialization=primary_edu.specialization[:150] if primary_edu and primary_edu.specialization else None,
            linkedin_url=personal_info.linkedin_url,
            github_url=personal_info.github_url,
            portfolio_url=personal_info.portfolio_url,
        )

        unidentified: list[str] = []
        if not personal_info.full_name:
            unidentified.append("full_name")
        if not personal_info.phone_number:
            unidentified.append("phone_number")
        if not personal_info.location:
            unidentified.append("location")
        if not personal_info.linkedin_url:
            unidentified.append("linkedin_url")
        if not personal_info.github_url:
            unidentified.append("github_url")
        if not education:
            unidentified.append("education")
        if not (skills.programming_languages or merged_tech):
            unidentified.append("technical_skills")
        if not work_experience:
            unidentified.append("work_experience")
        if not projects:
            unidentified.append("projects")
        if not certifications:
            unidentified.append("certifications")

        return ParsedResumeSchema(
            personal_info=personal_info,
            education=education,
            skills=skills,
            work_experience=work_experience,
            projects=projects,
            certifications=certifications,
            career_objective=career_objective,
            unidentified_fields=unidentified,
            profile_autofill=autofill,
            requires_ocr=False,
            parsing_notes=[],
        )

    @staticmethod
    def is_skill_grounded_in_text(skill: str, scrubbed_text: str) -> bool:
        """Return True only if `skill` literally appears in `scrubbed_text` with word/delimiter bounds."""
        candidate = " ".join(skill.split()).strip()
        if not candidate or not scrubbed_text:
            return False
        pattern = rf"(?<![A-Za-z0-9]){re.escape(candidate)}(?![A-Za-z0-9])"
        return bool(re.search(pattern, scrubbed_text, re.IGNORECASE))

    @classmethod
    def scrub_for_skill_extraction(cls, raw_text: str | None) -> str:
        """Return line-scrubbed text with sensitive PII lines/identifiers removed."""
        if not raw_text:
            return ""
        return "\n".join(_scrub_sensitive_lines(raw_text))

    @classmethod
    def scan_sensitive_patterns(cls, raw_text: str | None) -> list[str]:
        """Detect sensitive identity/banking patterns without returning raw values."""
        if not raw_text:
            return []
        warnings: list[str] = []
        if _AADHAAR_INLINE_RE.search(raw_text) or re.search(r"\b(?:aadhaar|aadhar|uidai)\b", raw_text, re.I):
            warnings.append("Possible Aadhaar/UIDAI reference detected. Remove ID numbers before sharing.")
        if _PAN_INLINE_RE.search(raw_text) or re.search(r"\bpan\s*(?:card|number|no\.?)\b", raw_text, re.I):
            warnings.append("Possible PAN card reference detected. Redact personal tax IDs.")
        if re.search(r"\b(?:ifsc|bank\s*(?:account|a/c|details)|credit\s*card|debit\s*card|cvv)\b", raw_text, re.I) or _CARD_INLINE_RE.search(raw_text):
            warnings.append("Possible bank or payment card details detected. Remove financial information.")
        if re.search(r"\b(?:otp|passcode|password|api[_\s]?key|secret[_\s]?key)\b", raw_text, re.I):
            warnings.append("Possible credential/OTP wording detected. Never include secrets in resumes.")
        return warnings

    @classmethod
    def extract_skills_bundle(
        cls,
        raw_text: str | None,
        extraction_status: ExtractionStatus = ExtractionStatus.COMPLETED,
    ) -> dict[str, list[str]]:
        """Extract categorized, text-grounded technical skills and competencies."""
        if extraction_status == ExtractionStatus.SCANNED_OR_EMPTY or not (raw_text or "").strip():
            return {
                "technical_skills": [],
                "programming_languages": [],
                "frameworks": [],
                "tools": [],
                "competencies": [],
            }

        clean_lines = _scrub_sensitive_lines(raw_text)
        _, sections = _split_sections(clean_lines)
        parsed_skills = _extract_skills(sections.get("skills", []), clean_lines)
        full_text = " ".join(clean_lines)

        tools: list[str] = []
        for group in (parsed_skills.development_tools, parsed_skills.databases, parsed_skills.cloud_platforms):
            for item in group:
                _dedupe_add(tools, item)

        technical_skills: list[str] = []
        for group in (
            parsed_skills.programming_languages,
            parsed_skills.frameworks,
            parsed_skills.databases,
            parsed_skills.development_tools,
            parsed_skills.cloud_platforms,
            parsed_skills.other_skills,
        ):
            for item in group:
                _dedupe_add(technical_skills, item)

        competencies: list[str] = []
        for alias, canonical in _COMPETENCY_TAXONOMY.items():
            pattern = rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])"
            if re.search(pattern, full_text, re.IGNORECASE):
                _dedupe_add(competencies, canonical)

        return {
            "technical_skills": technical_skills[:60],
            "programming_languages": list(parsed_skills.programming_languages[:40]),
            "frameworks": list(parsed_skills.frameworks[:40]),
            "tools": tools[:40],
            "competencies": competencies[:40],
        }
