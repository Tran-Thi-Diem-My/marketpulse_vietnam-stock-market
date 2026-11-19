from datetime import datetime, timezone


def rank_articles(articles, now, config):
    """Transparent experimental rules; no inferred independence or causal impact."""
    weights = config['weights']
    if set(weights) != {'relevance', 'importance', 'freshness', 'corroboration'} or abs(sum(weights.values()) - 1) > 1e-8:
        raise ValueError('Invalid news scoring weights')
    if config['freshness_half_life_hours'] <= 0 or any(value < 0 for value in weights.values()):
        raise ValueError('Invalid news ranking parameters')
    groups = {}
    for row in articles:
        groups.setdefault(row['title_key'], set()).add(row['publisher'])
    result = []
    for row in articles:
        age = max(0., (now.astimezone(timezone.utc) - datetime.fromisoformat(row['published_at'])).total_seconds() / 3600)
        parts = {'relevance': row['relevance'], 'importance': row['importance'],
                 'freshness': 100 * 2 ** (-age / config['freshness_half_life_hours']),
                 'corroboration': 0.}  # RSS publisher counts cannot establish source independence.
        score = sum(weights[name] * parts[name] for name in weights)
        result.append({**row, 'score': round(score, 2), 'scoreBreakdown': {k: round(v, 2) for k, v in parts.items()},
            'publisherOverlapCount': len(groups[row['title_key']]), 'independenceVerified': False,
            'rankingVersion': config['ranking_version']})
    return sorted(result, key=lambda row: (-row['score'], -datetime.fromisoformat(row['published_at']).timestamp(), row['id']))
