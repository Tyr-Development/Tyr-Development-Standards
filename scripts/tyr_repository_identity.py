"""Tyr repository ownership and actor identity are distinct trust boundaries."""
import re

HUMAN_LOGIN = "heatwaveqc"
HUMAN_ID = 22598785
ORG_LOGIN = "Tyr-Development"
ORG_ID = 365746652
BOT_LOGIN = "github-actions[bot]"
BOT_ID = 41898282
REPOSITORY_PATTERN = r"(?:heatwaveqc|Tyr-Development)/[A-Za-z0-9._-]+"
REPO = re.compile(REPOSITORY_PATTERN)

def namespace(repo):
    if not isinstance(repo, str) or not REPO.fullmatch(repo):
        raise ValueError("Not a Tyr repository")
    return repo.split("/", 1)[0]

def expected_owner(repo):
    return (HUMAN_LOGIN, HUMAN_ID, "User") if namespace(repo) == HUMAN_LOGIN else (ORG_LOGIN, ORG_ID, "Organization")

def owner_matches(repo, owner):
    login, uid, kind = expected_owner(repo)
    return (owner.get("login"), owner.get("id"), owner.get("type")) == (login, uid, kind)

def validate_environment(repo, env):
    if env.get("GITHUB_REPOSITORY_OWNER_ID") != str(expected_owner(repo)[1]):
        raise ValueError("Repository owner ID does not match trusted namespace")

def human(user):
    return (user.get("login"), user.get("id"), user.get("type")) == (HUMAN_LOGIN, HUMAN_ID, "User")

def authorized_comment(repo, comment):
    # Event authorization is strict. REST association is viewer-dependent.
    allowed = ("OWNER",) if namespace(repo) == HUMAN_LOGIN else ("MEMBER", "OWNER")
    return comment.get("author_association") in allowed and human(comment.get("user", {}))

def corroborated_comment(repo, comment):
    # A private org membership can appear as COLLABORATOR to a REST reader.
    # This is readback only, never event authorization or role-only trust.
    allowed = ("OWNER",) if namespace(repo) == HUMAN_LOGIN else ("MEMBER", "OWNER", "COLLABORATOR")
    return human(comment.get("user", {})) and comment.get("author_association") in allowed

def authorized_dispatch_actor(env, *, allow_bot=False):
    identities = {(HUMAN_LOGIN, str(HUMAN_ID))}
    if allow_bot:
        identities.add((BOT_LOGIN, str(BOT_ID)))
    return (env.get("GITHUB_ACTOR"), env.get("GITHUB_ACTOR_ID")) in identities and env.get("GITHUB_TRIGGERING_ACTOR") == env.get("GITHUB_ACTOR")
