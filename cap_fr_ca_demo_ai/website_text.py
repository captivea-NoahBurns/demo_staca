"""Visible text of a prospect's website, to give the AI facts about the company."""

import logging
import re
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

_logger = logging.getLogger(__name__)

MAX_CHARS = 6000
MAX_PAGES = 3  # home page + 2 pages describing the company
TIMEOUT = 15
HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; demo-data-preparation)'}
# Links worth following, in French and English (about us, services, products...)
USEFUL_LINK = re.compile(
    r'propos|qui[-\s]sommes|entreprise|notre[-\s]histoire|services?|produits?|solutions?|'
    r'expertise|about|company|products?|what[-\s]we[-\s]do', re.IGNORECASE)
SKIPPED_TAGS = ('script', 'style', 'noscript', 'svg', 'form', 'iframe', 'header', 'footer', 'nav')


def _get(url):
    response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    if 'html' not in response.headers.get('Content-Type', 'text/html'):
        return None
    return BeautifulSoup(response.text, 'html.parser')


def _page_text(soup):
    parts = []
    if soup.title and soup.title.string:
        parts.append(soup.title.string.strip())
    description = soup.find('meta', attrs={'name': 'description'})
    if description and description.get('content'):
        parts.append(description['content'].strip())
    for tag in soup(SKIPPED_TAGS):
        tag.decompose()
    for element in soup.find_all(['h1', 'h2', 'h3', 'p', 'li']):
        text = ' '.join(element.get_text(' ', strip=True).split())
        if len(text) > 2 and text not in parts:
            parts.append(text)
    return '\n'.join(parts)


def _useful_links(soup, base_url):
    host = urlparse(base_url).netloc
    links = []
    for anchor in soup.find_all('a', href=True):
        url = urljoin(base_url, anchor['href']).split('#')[0]
        if urlparse(url).netloc != host or url.rstrip('/') == base_url.rstrip('/') or url in links:
            continue
        if USEFUL_LINK.search(url) or USEFUL_LINK.search(anchor.get_text(' ', strip=True)):
            links.append(url)
    return links


def fetch_website_text(url):
    """Text of the home page and of up to two pages such as "about" or "services", at most
    MAX_CHARS characters. Empty when the site cannot be read: the AI then works from the name and
    URL alone, as Demo Data AI does without this module."""
    if not url:
        return ''
    if not urlparse(url).scheme:
        url = f'https://{url}'
    if urlparse(url).scheme not in ('http', 'https'):
        return ''
    try:
        home = _get(url)
    except requests.RequestException as error:
        _logger.warning('cap_fr_ca_demo_ai: cannot read %s: %s', url, error)
        return ''
    if home is None:
        return ''
    links = _useful_links(home, url)
    # half for the home page, the rest shared by the other pages
    texts = [_page_text(home)[:MAX_CHARS // 2]]
    share = MAX_CHARS // 2 // (MAX_PAGES - 1)
    for link in links[:MAX_PAGES - 1]:
        try:
            page = _get(link)
        except requests.RequestException:
            continue
        if page is not None:
            texts.append(_page_text(page)[:share])
    return '\n\n'.join(t for t in texts if t)[:MAX_CHARS]
