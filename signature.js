/**
 * Generates a pre-rendered HTML email signature.
 * The output is pure table-based HTML, safe to paste directly into Gmail.
 */

const ICON_BASE = 'https://cdn2.hubspot.net/hubfs/53/tools/email-signature-generator/icons';

const SOCIAL_ICONS = {
  linkedin: { icon: `${ICON_BASE}/linkedin-icon-dark-2x.png`, label: 'LinkedIn' },
  twitter:  { icon: `${ICON_BASE}/x-icon-dark-2x.png`,        label: 'Twitter/X' },
  facebook: { icon: `${ICON_BASE}/facebook-icon-dark-2x.png`,  label: 'Facebook' },
  instagram:{ icon: `${ICON_BASE}/instagram-icon-dark-2x.png`, label: 'Instagram' },
};

const CONTACT_ICONS = {
  phone:   `${ICON_BASE}/phone-icon-dark-2x.png`,
  email:   `${ICON_BASE}/email-icon-dark-2x.png`,
  website: `${ICON_BASE}/link-icon-dark-2x.png`,
  address: `${ICON_BASE}/address-icon-dark-2x.png`,
};

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function contactRow(iconUrl, href, text, iconColor, newTab) {
  const targetAttr = newTab ? ' target="_blank" rel="noopener noreferrer"' : '';
  const textHtml = href
    ? `<a href="${escapeHtml(href)}"${targetAttr} style="text-decoration:none;color:#000000;font-size:14px;">${escapeHtml(text)}</a>`
    : `<span style="color:#000000;font-size:14px;">${escapeHtml(text)}</span>`;
  return `
    <tr style="vertical-align:middle;height:28px;">
      <td width="26" style="vertical-align:middle;">
        <table cellpadding="0" cellspacing="0" border="0" role="presentation" style="width:26px;">
          <tbody><tr><td style="vertical-align:bottom;">
            <span style="display:inline-block;background-color:${escapeHtml(iconColor)};">
              <img src="${escapeHtml(iconUrl)}" width="18" height="18" style="display:block;">
            </span>
          </td></tr></tbody>
        </table>
      </td>
      <td style="padding:0;color:#000000;">
        ${textHtml}
      </td>
    </tr>`;
}

function socialButton(url, iconData, socialBgColor) {
  return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" aria-label="${escapeHtml(iconData.label)} profile" style="display:inline-block;padding:0;background-color:${escapeHtml(socialBgColor)};border-radius:50%;">
    <img src="${escapeHtml(iconData.icon)}" alt="${escapeHtml(iconData.label)}" width="24" height="24" border="0"
      style="background-color:${escapeHtml(socialBgColor)};max-width:24px;display:block;border-radius:inherit;">
  </a>`;
}

/**
 * @param {Object} opts
 * @param {string} opts.firstName
 * @param {string} opts.lastName
 * @param {string} opts.jobTitle
 * @param {string} opts.company
 * @param {string} opts.phone
 * @param {string} opts.email
 * @param {string} opts.website
 * @param {string} opts.address
 * @param {string} opts.photoUrl         - Profile photo URL
 * @param {string} opts.bannerUrl        - Banner image URL (shown below signature)
 * @param {string} opts.bannerLinkUrl    - URL the banner links to
 * @param {number} opts.bannerMaxWidth   - Max width of banner in px (default 600)
 * @param {Object} opts.social           - { linkedin, twitter, facebook, instagram } URLs
 * @param {string} opts.accentColor      - Divider + icon background color (default #FDB915)
 * @param {string} opts.socialBgColor    - Social icon background color (default #7075DB)
 * @param {string} opts.fontFamily       - Font family (default Arial)
 * @param {number} opts.photoSize        - Profile photo width in px (default 130)
 * @param {string} opts.disclaimer       - Optional legal disclaimer text
 */
function generateSignature(opts = {}) {
  const {
    firstName = '',
    lastName = '',
    jobTitle = '',
    company = '',
    phone = '',
    email = '',
    website = '',
    address = '',
    photoUrl = '',
    bannerUrl = '',
    bannerLinkUrl = '',
    bannerMaxWidth = 600,
    social = {},
    accentColor = '#FDB915',
    socialBgColor = '#7075DB',
    fontFamily = 'Arial',
    photoSize = 130,
    disclaimer = '',
  } = opts;

  const safeFontStack = `${escapeHtml(fontFamily)}, Arial, Helvetica, sans-serif`;
  const tableAttrs = `cellpadding="0" cellspacing="0" border="0" role="presentation"`;
  const tableBaseStyle = `vertical-align:top;font-size:14px;font-family:${safeFontStack};`;
  const tableBase = `${tableAttrs} style="${tableBaseStyle}"`;

  // --- Left column: photo + social icons ---
  const photoSection = photoUrl ? `
    <tr><td style="text-align:center;">
      <img src="${escapeHtml(photoUrl)}" alt="${escapeHtml(firstName || 'Profile photo')}" width="${photoSize}" height="${photoSize}"
        style="max-width:${photoSize}px;display:block;border-radius:4px;">
    </td></tr>
    <tr><td height="12" style="height:12px;line-height:12px;font-size:12px;">&nbsp;</td></tr>` : '';

  const socialLinks = Object.entries(social)
    .filter(([, url]) => url && SOCIAL_ICONS[url.toLowerCase().split('/')[2]] !== undefined || url)
    .map(([platform, url]) => {
      const iconData = SOCIAL_ICONS[platform];
      if (!iconData || !url) return '';
      return socialButton(url, iconData, socialBgColor) +
        `<span style="display:inline-block;width:5px;"></span>`;
    }).join('');

  const socialSection = socialLinks ? `
    <tr><td style="text-align:center;">
      <div>${socialLinks}</div>
    </td></tr>` : '';

  const leftCol = (photoUrl || socialLinks) ? `
    <td style="vertical-align:top;">
      <table ${tableBase}>
        <tbody>
          ${photoSection}
          ${socialSection}
        </tbody>
      </table>
    </td>
    <td width="46" style="width:46px;"></td>` : '';

  // --- Right column: name, company, contact details ---
  const nameHtml = `<p style="margin:0;font-size:18px;font-family:${safeFontStack};color:#000000;font-weight:600;line-height:28px;">
    <span>${escapeHtml(firstName)}</span>${firstName && lastName ? '<span>&nbsp;</span>' : ''}<span>${escapeHtml(lastName)}</span>
  </p>`;

  const jobTitleHtml = jobTitle ? `<div style="margin:0;font-weight:500;color:#666666;font-size:14px;line-height:22px;">${escapeHtml(jobTitle)}</div>` : '';
  const companyHtml = company ? `<div style="margin:0;font-weight:500;color:#000000;font-size:14px;line-height:22px;">${escapeHtml(company)}</div>` : '';

  const divider = `
    <table ${tableAttrs} style="${tableBaseStyle}width:100%;">
      <tbody>
        <tr><td height="16" style="height:16px;line-height:16px;font-size:16px;">&nbsp;</td></tr>
        <tr><td height="1" style="height:1px;background-color:${escapeHtml(accentColor)};line-height:1px;font-size:1px;">&nbsp;</td></tr>
        <tr><td height="16" style="height:16px;line-height:16px;font-size:16px;">&nbsp;</td></tr>
      </tbody>
    </table>`;

  const telHref = `tel:${phone.replace(/[\s\-().]/g, '')}`;
  const websiteHref = website.startsWith('http') ? website : `https://${website}`;
  const contactRows = [
    phone   && contactRow(CONTACT_ICONS.phone,   telHref,      phone,   accentColor, false),
    email   && contactRow(CONTACT_ICONS.email,   `mailto:${email}`, email, accentColor, false),
    website && contactRow(CONTACT_ICONS.website, websiteHref,  website, accentColor, true),
    address && contactRow(CONTACT_ICONS.address, null,         address, accentColor, false),
  ].filter(Boolean).join('');

  const contactTable = contactRows ? `
    <table ${tableAttrs} style="${tableBaseStyle}line-height:1;">
      <tbody>${contactRows}</tbody>
    </table>` : '';

  const disclaimerHtml = disclaimer ? `
    <table ${tableBase}>
      <tbody><tr>
        <td colspan="3" style="max-width:400px;font-size:11px;padding-top:12px;color:#888888;line-height:1.4;">
          <p style="margin:0;">${escapeHtml(disclaimer)}</p>
        </td>
      </tr></tbody>
    </table>` : '';

  const rightCol = `
    <td style="padding:0;vertical-align:middle;">
      ${nameHtml}
      ${jobTitleHtml}
      ${companyHtml}
      ${divider}
      ${contactTable}
      ${disclaimerHtml}
    </td>`;

  // --- Banner row ---
  const bannerRow = bannerUrl ? `
    <tr><td>
      <table ${tableBase}>
        <tbody>
          <tr><td height="16" style="height:16px;line-height:16px;font-size:16px;">&nbsp;</td></tr>
          <tr><td>
            ${bannerLinkUrl
              ? `<a href="${escapeHtml(bannerLinkUrl)}" target="_blank" rel="noopener noreferrer" style="display:block;">`
              : ''}
            <img src="${escapeHtml(bannerUrl)}" alt="Banner" border="0"
              style="display:block;max-width:${parseInt(bannerMaxWidth, 10)}px;width:100%;border:0;text-decoration:none;">
            ${bannerLinkUrl ? '</a>' : ''}
          </td></tr>
        </tbody>
      </table>
    </td></tr>` : '';

  return `<table ${tableBase}>
  <tbody>
    <tr>
      <td>
        <table ${tableBase}>
          <tbody>
            <tr>
              ${leftCol}
              ${rightCol}
            </tr>
          </tbody>
        </table>
      </td>
    </tr>
    ${bannerRow}
  </tbody>
</table>`;
}

module.exports = { generateSignature };
