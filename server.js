const express = require('express');
const cors = require('cors');
const path = require('path');
const { generateSignature } = require('./signature');

const app = express();
const PORT = process.env.PORT || 3000;

app.use(cors());
app.use(express.json());
app.use(express.static(path.join(__dirname, 'public')));

/**
 * POST /api/generate
 * Accepts JSON body with signature fields, returns { html: '...' }
 *
 * Body fields:
 *   firstName, lastName, jobTitle, company,
 *   phone, email, website, address,
 *   photoUrl, bannerUrl, bannerLinkUrl, bannerMaxWidth,
 *   social: { linkedin, twitter, facebook, instagram },
 *   accentColor, socialBgColor, fontFamily, photoSize,
 *   disclaimer
 */
app.post('/api/generate', (req, res) => {
  try {
    const html = generateSignature(req.body);
    res.json({ html });
  } catch (err) {
    res.status(400).json({ error: err.message });
  }
});

/**
 * GET /api/generate
 * Query-string version for easy CRM integration.
 * social links: ?linkedin=URL&twitter=URL etc.
 */
app.get('/api/generate', (req, res) => {
  try {
    const {
      firstName, lastName, jobTitle, company,
      phone, email, website, address,
      photoUrl, bannerUrl, bannerLinkUrl, bannerMaxWidth,
      linkedin, twitter, facebook, instagram,
      accentColor, socialBgColor, fontFamily, photoSize,
      disclaimer,
    } = req.query;

    const html = generateSignature({
      firstName, lastName, jobTitle, company,
      phone, email, website, address,
      photoUrl, bannerUrl, bannerLinkUrl,
      bannerMaxWidth: bannerMaxWidth ? Number(bannerMaxWidth) : undefined,
      social: { linkedin, twitter, facebook, instagram },
      accentColor, socialBgColor, fontFamily,
      photoSize: photoSize ? Number(photoSize) : undefined,
      disclaimer,
    });

    // Return just HTML if ?format=html, otherwise JSON
    if (req.query.format === 'html') {
      res.type('text/html').send(html);
    } else {
      res.json({ html });
    }
  } catch (err) {
    res.status(400).json({ error: err.message });
  }
});

app.listen(PORT, () => {
  console.log(`Signature generator running at http://localhost:${PORT}`);
});

module.exports = app;
