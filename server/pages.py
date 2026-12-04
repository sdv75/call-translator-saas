"""Server-rendered, localized pages with safe text-only substitutions."""

import json
import re
from html import escape

from .locales import LANGUAGES, language_names, messages


def table(kind, title, headings, *, note='call_note'):
    return f'''<section class="panel history-panel" aria-labelledby="{kind}-title">
      <div class="panel-heading"><h2 id="{kind}-title">{{{{{title}}}}}</h2><span class="subtle">{{{{per_page}}}}</span></div>
      <p class="subtle">{{{{{note}}}}}</p><div class="table-scroll" tabindex="0" role="region" aria-labelledby="{kind}-title">
      <table><thead><tr>{''.join('<th scope="col">{{'+h+'}}</th>' for h in headings)}</tr></thead><tbody id="{kind}"></tbody></table></div>
      <p id="{kind}-status" class="empty-state" role="status">{{{{loading}}}}</p>
      <button id="{kind}-retry" class="secondary small" hidden>{{{{retry}}}}</button>
      <div class="pagination"><span id="{kind}-page" class="subtle"></span><div>
      <button id="{kind}-prev" class="secondary small" disabled aria-label="{{{{{title}}}}}: {{{{previous}}}}">← {{{{previous}}}}</button>
      <button id="{kind}-next" class="secondary small" disabled aria-label="{{{{{title}}}}}: {{{{next}}}}">{{{{next}}}} →</button></div></div></section>'''


def history_table(kind, title, *, all_clients=False):
    headings = (['client'] if all_clients else []) + (['date', 'time', 'duration', 'speech', 'spent']
        if kind.endswith('calls') else ['date', 'topups', 'credited', 'amount', 'status'])
    return table(kind, title, headings, note='call_note' if kind.endswith('calls') else 'topup_note')


QUICK_STEPS = '''<ol class="quick-steps">
    <li><span class="step-index">01</span><span class="step-time">{{time_short}}</span><h3>{{step_login}}</h3><p>{{step_login_text}}</p></li>
    <li><span class="step-index">02</span><span class="step-time">{{time_install}}</span><h3>{{step_install}}</h3><p>{{step_install_text}}</p></li>
    <li><span class="step-index">03</span><span class="step-time">{{time_setup}}</span><h3>{{step_setup}}</h3><p>{{step_setup_text}}</p></li>
    <li><span class="step-index">04</span><span class="step-time">{{time_short}}</span><h3>{{step_call}}</h3><p>{{step_call_text}}</p></li></ol>'''


def summary_cards(prefix, fields):
    return '<div class="owner-summary">' + ''.join(
        f'<article><span>{{{{{label}}}}}</span><strong id="{prefix}-{field}">—</strong></article>'
        for field, label in fields) + '</div>'


PAGES = {
    '/': ('home_title', '''
      <section class="hero"><div class="hero-copy"><p class="eyebrow"><span class="live-dot"></span>Windows · Chrome · Google Meet</p>
      <h1 class="stacked-title"><span>{{hero_voice}}</span><span>{{hero_two_way}}</span><span>{{hero_online}}</span></h1><p class="lead">{{hero_description}}<br><span id="language-count">{{language_availability}}</span></p>{languages_list}
      <div class="trial-note"><strong>{{trial}}</strong><span>{{trial_hint}}</span></div>
      <div class="actions"><a class="button" href="{base}/auth/google">{{try_free}} ↗</a><a class="text-link" href="{base}/install">{{how_install}} →</a></div>
      <p class="microcopy">{{google_only}}</p><div class="compatibility"><span>Windows</span><span>Google Chrome</span><span>Google Meet</span></div></div>
      <div class="conversation-preview" aria-label="{{demo}}"><div class="preview-top"><span class="live-dot"></span><span>{{demo_title}}</span><span class="preview-mark" aria-hidden="true">↗</span></div>
      <div class="speaker"><span class="avatar">A</span><span>{{you}}<small>{{demo_source}}</small></span></div>
      <div class="bubble"><p lang="{demo_lang}">{{demo_original}}</p><p lang="en">Let’s talk about your idea.</p></div>
      <div class="speaker right"><span>{{other}}<small>{{demo_target}}</small></span><span class="avatar mint">S</span></div>
      <div class="bubble incoming"><p lang="en">Sounds good. Where do we start?</p><p lang="{demo_lang}">{{demo_reply}}</p></div>
      <div class="preview-bottom"><span class="waveform" aria-hidden="true">▂ ▅ ▃ ▇ ▄ ▆ ▂ ▅ ▃</span><span>{{demo_footer}}</span></div><p class="preview-caption">{{demo}}</p></div></section>
      <section class="value-strip" aria-label="{{about}}"><div><strong>{{speech_only}}</strong><span>{{silence_free}}</span></div><div><strong>{{no_drivers}}</strong><span>{{other_no_setup}}</span></div><div><strong>{{confidential}}</strong><span>{{transcripts_local}}</span></div></section>
      <section class="section-block"><div class="section-heading"><div><p class="eyebrow">{{easy_start}}</p><h2>{{four_steps}}</h2></div><a class="text-link" href="{base}/install">{{guide}} →</a></div>
      ''' + QUICK_STEPS + '''<p class="microcopy">{{time_note}}</p></section>
      <section class="pricing-banner"><div><p class="eyebrow">{{pricing}}</p><h2>{{start_free}}</h2><p>{{trial_terms}}</p></div><a class="button secondary" href="{base}/pricing">{{see_pricing}} →</a></section>'''),
    '/account': ('account', '''
      <div class="page-heading"><div><p class="eyebrow">{{your_space}}</p><h1>{{account}}</h1></div><a class="text-link" href="{base}/install">{{install_help}} ↗</a></div>
      <p id="account-status" role="status" aria-live="polite">{{checking}}</p>
      <section id="signed-out" class="login-panel panel" hidden><span class="trial-pill">{{trial_full}}</span><h2>{{login_heading}}</h2><p>{{login_description}}</p><a class="button" id="google-login" href="{base}/auth/google">{{google_login}} ↗</a><p class="microcopy">Windows · Google Chrome · Google Meet</p></section>
      <section id="signed-in" hidden><div class="account-toolbar"><p id="account-email" class="subtle"></p><button id="logout" class="secondary small">{{logout}}</button></div>
      <div class="account-overview"><section class="balance-card"><p>{{balance}}</p><strong id="balance">—</strong><p id="active-call">{{no_active}}</p><a href="{base}/pricing">{{pricing}} ↗</a></section>
      <section class="panel setup-card"><p class="eyebrow">{{ready}}</p><h2>{{install_connect}}</h2><p>{{app_description}}</p><div class="actions"><a id="installer-download" class="button" href="{base}/download/setup" hidden>{{download}} ↓</a><a class="text-link" href="{base}/install">{{guide}} →</a></div><p id="installer-status" class="microcopy"></p></section></div>
      <section id="buy-packages" class="panel buy-panel" hidden><p class="eyebrow">{{paid_plans}}</p><div class="buy-buttons"><button type="button" class="buy-package" data-package="100">100 {{minutes}} · $9</button><button type="button" class="buy-package" data-package="500">500 {{minutes}} · $29</button><button type="button" class="buy-package" data-package="1500">1500 {{minutes}} · $69</button></div><p id="buy-status" class="microcopy" role="status"></p></section>
      <div class="account-tabs" role="tablist" aria-label="{{account_sections}}">
      <button id="tab-connection" role="tab" aria-controls="panel-connection" aria-selected="true" tabindex="0">{{connection}}</button>
      <button id="tab-calls" role="tab" aria-controls="panel-calls" aria-selected="false" tabindex="-1">{{calls}}</button>
      <button id="tab-topups" role="tab" aria-controls="panel-topups" aria-selected="false" tabindex="-1">{{topups}}</button>
      <button id="owner-link" role="tab" aria-controls="owner" aria-selected="false" tabindex="-1" hidden>{{owner}}</button></div>
      <section id="panel-connection" role="tabpanel" aria-labelledby="tab-connection"><div class="connection-grid">
      <article class="panel"><p class="eyebrow">{{connection}}</p><h2>{{link_extension}}</h2><p>{{code_description}}</p><button id="pair-device">{{create_code}}</button><output id="pair-code" class="code" hidden></output><button id="copy-code" class="secondary" hidden>{{copy}}</button></article>
      <article class="panel"><p class="eyebrow">{{security}}</p><h2>{{devices}}</h2><ul id="devices" class="rows"></ul></article></div></section>
      <section id="panel-calls" role="tabpanel" aria-labelledby="tab-calls" hidden>''' + history_table('calls', 'call_history') + '''</section>
      <section id="panel-topups" role="tabpanel" aria-labelledby="tab-topups" hidden>''' + history_table('topups', 'topup_history') + '''</section>
      <section id="owner" role="tabpanel" aria-labelledby="owner-link" hidden><div class="section-heading"><div><p class="eyebrow">{{owner_only}}</p><h2>{{all_clients}}</h2></div></div>
      ''' + summary_cards('owner', [('clients', 'clients'), ('count', 'calls'), ('speech', 'speech'), ('active', 'active_calls')]) + '''
      <div id="owner-users-list">''' + table('owner-users', 'clients', ['client', 'balance', 'calls', 'duration', 'speech', 'topups_count', 'spent'], note='call_note') + '''</div>
      <section id="owner-user-detail" hidden aria-labelledby="owner-user-title"><button id="owner-user-back" class="secondary small">← {{back_users}}</button><h2 id="owner-user-title" tabindex="-1"></h2><p id="owner-user-status" role="status"></p>
      ''' + summary_cards('user', [('balance', 'balance'), ('calls-count', 'calls'), ('duration', 'duration'), ('speech', 'speech'), ('spent', 'spent'), ('paid', 'paid_total')]) + '''<p id="user-unknown" class="subtle"></p>
      ''' + history_table('user-calls', 'user_calls') + history_table('user-topups', 'user_topups') + '''</section>
      <details class="all-history"><summary>{{all_topups}}</summary>''' + history_table('owner-topups', 'all_topups', all_clients=True) + '''</details>
      <details class="all-history"><summary>{{all_calls}}</summary>''' + history_table('owner-calls', 'all_calls', all_clients=True) + '''</details>
      </section></section>'''),
    '/install': ('install', '''
      <p class="eyebrow">Windows · Chrome · Google Meet</p><h1>{{install_heading}}<br><span>{{install_heading_2}}</span></h1><p class="lead">{{install_lead}}</p>
      ''' + QUICK_STEPS + '''<p class="microcopy">{{time_note}}</p><div class="install-guide">
      <details open><summary><span>01</span>{{step_login}}</summary><div><p>{{install_step_1}}</p><a class="button" href="{base}/account">{{open_account}} →</a></div></details>
      <details><summary><span>02</span>{{install_step_2}}</summary><div><ol><li>{{install_2a}}</li><li>{{install_2b}}</li><li>{{install_2c}}</li><li>{{install_2d}}</li></ol><p class="microcopy">{{manual_note}}</p></div></details>
      <details><summary><span>03</span>{{install_step_3}}</summary><div><ol><li>{{install_3a}}</li><li>{{install_3b}}</li><li>{{install_3c}}</li><li>{{install_3d}}</li></ol></div></details>
      <details><summary><span>04</span>{{step_call}}</summary><div><ol><li>{{install_4a}}</li><li>{{install_4b}}</li></ol><p>{{install_4c}}</p></div></details></div>
      <section class="section-block"><h2>{{useful}}</h2><div class="install-guide"><details><summary>{{transcripts_question}}</summary><div><p>{{transcripts_answer}}</p></div></details><details><summary>{{voices_question}}</summary><div><p>{{voices_answer}}</p></div></details></div></section>'''),
    '/pricing': ('pricing', '''
      <p class="eyebrow">{{pricing}}</p><h1>{{pricing_heading}}<br><span>{{pricing_heading_2}}</span></h1><p class="lead">{{pricing_lead}}</p>
      <div class="pricing-grid"><article class="trial-plan"><span class="trial-pill">{{available_now}}</span><h2>{{try}}</h2><div class="plan-price">5 <span>{{minutes}}</span></div><p class="plan-cost">{{free}}</p><ul class="check-list"><li>{{once_google}}</li><li>{{no_expiry}}</li><li>{{use_in_parts}}</li></ul><a class="button" href="{base}/auth/google">{{try_free}} ↗</a></article>''' + ''.join(
          f'<article class="panel paid-plan"><h2>{minutes} {{{{minutes}}}}</h2><div class="package-price">${price}</div><p>{{{{package_terms}}}}</p><p>{{{{pricing_lead}}}}</p><button type="button" class="button buy-package" data-package="{minutes}">{{{{plan_buy}}}} ↗</button></article>'
          for minutes, price in ((100, 9), (500, 29), (1500, 69))) + '''</div><p id="pricing-status" class="subtle" role="status"></p><p class="billing-note">{{billing_note}}</p>'''),
    '/privacy': ('privacy', '''<p class="eyebrow">{{privacy}}</p><h1>{{privacy_heading}}</h1><h2>{{account_data}}</h2><p>{{privacy_account}}</p><h2>{{audio_translation}}</h2><p>{{privacy_audio}}</p><h2>{{transcripts}}</h2><p>{{privacy_storage}}</p><p>{{privacy_contact}}</p>'''),
    '/terms': ('terms', '''<p class="eyebrow">{{terms}}</p><h1>{{before_start}}</h1><p>{{operator_terms}}</p><h2>{{trial_kind}}</h2><p>{{trial_policy}}</p><h2>{{about}}</h2><p>{{service_terms}}</p><p>{{failure_terms}}</p><p>{{terms_contact}} <a class="text-link" href="{base}/refund">{{refund}} →</a></p>'''),
    '/refund': ('refund', '''<p class="eyebrow">{{refund}}</p><h1>{{refund_heading}}</h1><p>{{refund_no_expiry}}</p><p>{{refund_unused}}</p><p>{{refund_partial}}</p><p>{{refund_tech}}</p>'''),
    '/support': ('support', '''<p class="eyebrow">{{support}}</p><h1>{{support_heading}}</h1><div class="install-guide"><details open><summary>{{stopped_question}}</summary><div><p>{{stopped_answer}}</p></div></details><details><summary>{{second_question}}</summary><div><p>{{second_answer}}</p></div></details></div><p>{{support_contact_label}} <a class="text-link" href="mailto:support@calltranslator.net">support@calltranslator.net</a></p><p><a class="text-link" href="{base}/install">{{guide}} →</a></p>'''),
}


def render(page: str, base: str, language='uk', language_count=None, language_codes=None):
    language = language if language in LANGUAGES else 'uk'
    copy = messages(language)
    count = len(language_codes) if language_codes is not None else language_count
    copy['language_availability'] = (copy['language_count'].format(count=count)
                                     if count is not None else copy['language_unknown'])
    if language_codes:
        items = ''.join(f'<li>{escape(name)}</li>' for name in language_names(language_codes, language))
        show = escape(copy['show_languages'].format(count=len(language_codes)))
        languages_list = f'<details class="languages-details"><summary>{show}</summary><p class="microcopy">{{{{languages_pair_note}}}}</p><ul class="language-pills">{items}</ul></details>'
    else:
        languages_list = ''
    safe_base = escape(base, quote=True)
    title, content = PAGES[page]
    nav = ''.join(f'<a href="{safe_base}{path}?lang={language}"' + (' aria-current="page"' if page == path else '') + f'>{{{{{key}}}}}{" ↗" if path == "/account" else ""}</a>'
                  for path, key in (('/install', 'install'), ('/pricing', 'pricing'), ('/account', 'account_short')))
    switcher = ''.join(f'<a href="{safe_base}{page}?lang={code}" lang="{code}" hreflang="{code}"' + (' aria-current="true"' if code == language else '') + f'>{label}</a>'
                      for code, label in (('uk', 'УКР'), ('ru', 'РУС'), ('en', 'ENG')))
    content = content.replace('{base}', safe_base).replace('{demo_lang}', 'ru' if language == 'ru' else 'uk').replace('{languages_list}', languages_list)
    # Keep the selection across internal navigation; auth and download URLs remain unchanged.
    content = re.sub(r'(href="' + re.escape(safe_base) + r'/(?:account|install|pricing|privacy|terms|refund|support))"', rf'\1?lang={language}"', content)
    html = f'''<!doctype html><html lang="{language}" data-base="{safe_base}"><head>
      <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="description" content="{{{{meta}}}}">
      <title>{escape(copy[title])} — Call Translator</title><link rel="icon" href="{safe_base}/assets/logo.svg" type="image/svg+xml">
      <link rel="stylesheet" href="{safe_base}/assets/site.css"><script src="{safe_base}/assets/site.js" defer></script></head><body>
      <a class="skip-link" href="#main">{{{{skip}}}}</a><header class="site-header"><a class="brand" href="{safe_base}/?lang={language}" aria-label="Call Translator"><img src="{safe_base}/assets/logo.svg" width="38" height="38" alt=""><span>Call<span class="brand-light">Translator</span></span></a>
      <div class="header-links"><nav aria-label="{{{{nav}}}}">{nav}</nav><nav class="language-switcher" aria-label="{{{{site_language}}}}">{switcher}</nav></div></header>
      <main id="main" class="{'home' if page == '/' else 'account-page' if page == '/account' else 'content-page'}">{content}</main>
      <footer><div><a class="footer-brand" href="{safe_base}/?lang={language}">Call Translator</a><p>{{{{footer}}}}</p><small>support@calltranslator.net</small></div><nav aria-label="{{{{info}}}}"><a href="{safe_base}/privacy?lang={language}">{{{{privacy}}}}</a><a href="{safe_base}/terms?lang={language}">{{{{terms}}}}</a><a href="{safe_base}/refund?lang={language}">{{{{refund}}}}</a><a href="{safe_base}/support?lang={language}">{{{{support}}}}</a></nav></footer></body></html>'''
    html = re.sub(r'\{\{([a-z_][a-z_0-9]*)\}\}', lambda match: escape(copy[match[1]], quote=True), html)
    payload = '<template id="site-messages">' + escape(json.dumps(copy, ensure_ascii=False)) + '</template>'
    return html.replace('</body>', payload + '</body>')
