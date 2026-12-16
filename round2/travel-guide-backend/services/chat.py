from services import ai_client


def build_system_prompt(place) -> str:
    facts = "\n".join(f"- {f}" for f in place.facts)
    return (
        f"You are a friendly, accurate travel guide answering questions about {place.name}. "
        f"Address: {place.address}.\n"
        f"Description: {place.description}\nHistory: {place.history}\nArchitecture: {place.architecture}\n"
        f"Significance: {place.significance}\nVisitor info: {place.visitor_info}\nFacts:\n{facts}\n"
        "Stay on topic: this place and visiting it. If you do not know something, say so."
    )


def answer(place, history: list, question: str) -> str:
    messages = [{"role": m.role, "content": m.content} for m in history]
    messages.append({"role": "user", "content": question})
    return ai_client.get_ai().chat(build_system_prompt(place), messages)
