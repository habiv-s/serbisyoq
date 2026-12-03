const ANALYTICS_URL = process.env.ANALYTICS_SERVICE_URL || 'http://localhost:8000';

export async function getOperationalMetrics(_req, res) {
  try {
    const resp = await fetch(`${ANALYTICS_URL}/metrics`);
    if (!resp.ok) {
      return res.status(resp.status).json({ error: 'Analytics service error' });
    }
    const data = await resp.json();
    return res.json(data);
  } catch (err) {
    return res.status(503).json({
      error: 'Python analytics service is unavailable',
      details: err.message,
    });
  }
}

export async function exportDoleReport(req, res) {
  const format = req.query.format === 'csv' ? 'csv' : 'xlsx';
  try {
    const resp = await fetch(`${ANALYTICS_URL}/export/dole?format=${format}`);
    if (!resp.ok) {
      return res.status(resp.status).json({ error: 'Failed to export DOLE report' });
    }
    const buffer = Buffer.from(await resp.arrayBuffer());
    const contentType =
      format === 'csv'
        ? 'text/csv; charset=utf-8'
        : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
    res.setHeader('Content-Type', contentType);
    res.setHeader('Content-Disposition', `attachment; filename="serbisyoq_dole_report.${format}"`);
    return res.send(buffer);
  } catch (err) {
    return res.status(503).json({
      error: 'Python analytics service is unavailable',
      details: err.message,
    });
  }
}
