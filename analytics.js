const analyticsMeasurementId = 'G-Y4Z1QXZM3K';
const analyticsEnabled = location.protocol === 'https:'
  && ['debuglog.site', 'www.debuglog.site', 'debug-log-phi.vercel.app'].includes(location.hostname);
let analyticsPage;

function analyticsPageView(area, screen, caseId) {
  if (!analyticsEnabled) return;
  const path = screen === 'case' ? `/${area}/case/${encodeURIComponent(caseId)}`
    : screen === 'write' ? `/${area}/write` : `/${area}`;
  const pageLocation = location.origin + path;
  if (analyticsPage?.page_location === pageLocation) return;

  const referrer = analyticsPage?.page_location || (document.referrer ? new URL(document.referrer).origin : '');
  const areaTitle = area === 'launch' ? '홍보' : 'AI 에이전트';
  const screenTitle = { list: '사례 목록', case: '사례 상세', write: '사례 쓰기' }[screen];
  const page = {
    page_location: pageLocation,
    page_referrer: referrer,
    page_title: `디버그로그 · ${areaTitle} · ${screenTitle}`,
  };

  if (!analyticsPage) {
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () { window.dataLayer.push(arguments); };
    window.gtag('js', new Date());
    const query = new URLSearchParams(location.search);
    for (const source of ['source', 'medium']) {
      const value = query.get(`utm_${source}`);
      if (value && /^[a-z][a-z0-9._-]{0,47}$/i.test(value)) {
        window.gtag('set', `campaign_${source}`, value.toLowerCase());
      }
    }
    window.gtag('config', analyticsMeasurementId, {
      ...page,
      send_page_view: false,
      allow_google_signals: false,
      allow_ad_personalization_signals: false,
    });

    const script = document.createElement('script');
    script.async = true;
    script.src = `https://www.googletagmanager.com/gtag/js?id=${analyticsMeasurementId}`;
    document.head.append(script);
  }

  analyticsPage = page;
  window.gtag('set', page);
  analyticsEvent('page_view', { area, screen });
}

function analyticsEvent(name, parameters) {
  if (!analyticsPage) return;
  window.gtag('event', name, { ...analyticsPage, ...parameters });
}
