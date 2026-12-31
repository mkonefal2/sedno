const UPSTREAM_URL =
  'https://raw.githubusercontent.com/mkonefal2/sedno/editions-data/latest.json';

const CORS_HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
};

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: CORS_HEADERS,
  });
}

export async function onRequestGet(context) {
  try {
    const upstream = await fetch(UPSTREAM_URL, {
      headers: {
        'User-Agent': 'SednoPagesProxy/1.0',
        Accept: 'application/json',
      },
      cf: {
        cacheTtl: 300,
        cacheEverything: true,
      },
    });

    if (!upstream.ok) {
      return context.next();
    }

    const body = await upstream.text();
    const parsed = JSON.parse(body);

    if (
      !parsed ||
      typeof parsed.edition_date !== 'string' ||
      !Array.isArray(parsed.cards) ||
      parsed.cards.length === 0
    ) {
      return context.next();
    }

    return new Response(body, {
      status: 200,
      headers: {
        ...CORS_HEADERS,
        'Content-Type': 'application/json; charset=utf-8',
        'Cache-Control': 'public, max-age=300, must-revalidate',
        'X-Content-Type-Options': 'nosniff',
        'X-Sedno-Source': 'editions-data',
      },
    });
  } catch {
    return context.next();
  }
}
