"""Role-aware query expansion and relevance scoring for /find and /search."""

from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class RoleProfile:
    """Search intent keywords and URL/text signals for a specific agent role."""

    name: str
    query_terms: str
    positive_terms: tuple[str, ...]
    url_hints: tuple[str, ...]


ROLE_PROFILES: dict[str, RoleProfile] = {
    "sales": RoleProfile(
        name="sales",
        query_terms="pricing plans cost per seat",
        positive_terms=(
            "pricing",
            "price",
            "plan",
            "plans",
            "seat",
            "per user",
            "per month",
            "billing",
            "tier",
            "enterprise",
            "quote",
            "discount",
            "free plan",
            "annual",
        ),
        url_hints=("/pricing", "/plans", "/billing", "/enterprise"),
    ),
    "security": RoleProfile(
        name="security",
        query_terms="security isolation architecture",
        positive_terms=(
            "security",
            "isolation",
            "isolate",
            "isolates",
            "v8",
            "sandbox",
            "breach",
            "breaches",
            "vulnerability",
            "vulnerabilities",
            "cve",
            "advisory",
            "incident",
            "soc 2",
            "soc2",
            "iso 27001",
            "compliance",
            "encryption",
            "trust",
            "disclosure",
            "audit",
        ),
        url_hints=("/security", "/trust", "/compliance", "/advisories", "/reference/security", "nvd.nist.gov", "cve"),
    ),
    "engineering": RoleProfile(
        name="engineering",
        query_terms="documentation limits reference",
        positive_terms=(
            "api",
            "rate limit",
            "rate limits",
            "requests per",
            "quota",
            "memory",
            "cpu",
            "endpoint",
            "endpoints",
            "sdk",
            "reference",
            "documentation",
            "webhook",
            "authentication",
            "developer",
            "latency",
            "limits",
            "http",
        ),
        url_hints=("/docs", "/api", "/developer", "/reference", "/limits", "docs.", "developer.", "developers."),
    ),
    "finance": RoleProfile(
        name="finance",
        query_terms="pricing cost",
        positive_terms=(
            "pricing",
            "cost",
            "charge",
            "monthly",
            "minimum",
            "million",
            "requests",
            "billing",
            "fee",
            "fees",
            "plan",
            "paid",
            "rate",
            "usage",
        ),
        url_hints=("/pricing", "/plans", "/billing", "/workers/platform/pricing"),
    ),
}


def get_role_profile(role: str) -> RoleProfile | None:
    """Return normalized role profile if known."""
    return ROLE_PROFILES.get(role.strip().lower())


def expand_query_for_role(query: str, role: str) -> str:
    """Expand a user query with role-specific search terms without mutating raw query."""
    cleaned_role = role.strip().lower()
    if not cleaned_role:
        return query
    profile = get_role_profile(cleaned_role)
    if profile is not None:
        return f"{query} {cleaned_role} {profile.query_terms}"
    return f"{query} {cleaned_role}"


_ROLE_STOPWORDS = {
    "a", "an", "and", "at", "for", "in", "large", "of", "on", "open", "or",
    "setting", "the", "to", "up", "with",
}
_ROLE_SYNONYMS: dict[str, tuple[str, ...]] = {
    "disaster": ("emergency", "crisis", "fema", "flood", "hurricane", "storm", "shelter", "relief", "evacuation", "humanitarian"),
    "relief": ("emergency", "aid", "response", "shelter", "disaster", "humanitarian", "recovery"),
    "coordinator": ("logistics", "command", "deployment", "response", "operations", "incident"),
    "festival": ("event", "events", "concert", "concerts", "fair", "fairs", "outdoor", "crowd", "concessions", "vendor", "vendors", "hospitality"),
    "planner": ("planning", "logistics", "venue", "catering", "attendees", "guests", "crowd"),
    "community": ("public", "neighborhood", "civic", "resident", "residents", "outreach", "municipal"),
    "official": ("city", "municipal", "county", "permit", "permits", "inspection", "ordinance", "zoning", "regulation", "health", "code"),
    "cooking": ("culinary", "kitchen", "food", "prep", "chef", "nutrition", "teaching", "demonstration"),
    "course": ("class", "classes", "curriculum", "training", "workshop", "workshops", "lesson", "lessons", "education"),
}


def score_role_fit(role: str, *, url: str, title: str, snippet: str) -> tuple[float, list[str]]:
    """Score how well a candidate result matches the requested role (0.0 to 1.0)."""
    cleaned_role = role.strip().lower()
    if not cleaned_role:
        return 0.0, []

    haystack = f"{title} {snippet}".lower()
    url_lower = url.lower()
    combined = f"{haystack} {url_lower}"
    profile = get_role_profile(cleaned_role)
    if profile is None:
        if cleaned_role in haystack or cleaned_role in url_lower:
            return 0.65, [cleaned_role]
        role_words = [
            word
            for word in re.findall(r"[a-z0-9]+", cleaned_role)
            if len(word) >= 3 and word not in _ROLE_STOPWORDS
        ]
        matched_words: list[str] = []
        score = 0.0
        for word in role_words:
            stem = word[:5] if len(word) >= 6 else word
            if re.search(rf"(?<![a-z0-9]){re.escape(stem)}[a-z0-9]*", combined):
                matched_words.append(word)
                score += 0.28
                continue
            for syn in _ROLE_SYNONYMS.get(word, ()):
                if re.search(rf"(?<![a-z0-9]){re.escape(syn)}[a-z0-9]*", combined):
                    matched_words.append(syn)
                    score += 0.16
                    break
        if not matched_words:
            return 0.0, []
        return min(1.0, round(score, 2)), list(dict.fromkeys(matched_words))

    matched_terms: list[str] = []
    score = 0.0

    for term in profile.positive_terms:
        if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", haystack):
            matched_terms.append(term)
            score += 0.14

    if profile.name == "security" and ("security-model" in url_lower or "how-workers-works" in url_lower):
        matched_terms.append("security-model")
        score += 0.30

    for hint in profile.url_hints:
        if hint in url_lower:
            matched_terms.append(hint)
            score += 0.22

    # Slight penalty when a page strongly signals a different role and lacks ours.
    if not matched_terms:
        for other_name, other_profile in ROLE_PROFILES.items():
            if other_name == profile.name:
                continue
            if any(hint in url_lower for hint in other_profile.url_hints):
                score -= 0.15
                break

    return round(min(max(score, -0.2), 1.0), 2), list(dict.fromkeys(matched_terms))
