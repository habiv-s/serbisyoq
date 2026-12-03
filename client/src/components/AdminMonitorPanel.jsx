import { useState } from 'react';
import { Eye, EyeOff, Film, Image as ImageIcon, Link2, Save, Trash2, Upload } from 'lucide-react';
import { api } from '../services/api.js';

export function AdminMonitorPanel({ config, onRefresh, onStatus }) {
  const [announcementText, setAnnouncementText] = useState(
    config?.settings?.announcement_text ||
      'Welcome to PESO! Please prepare your required documents and monitor this screen.'
  );
  const [slideDuration, setSlideDuration] = useState(
    String(config?.settings?.slide_duration_seconds || 8)
  );
  const [savingSettings, setSavingSettings] = useState(false);

  // Upload file state
  const [selectedFile, setSelectedFile] = useState(null);
  const [uploadTitle, setUploadTitle] = useState('');
  const [uploading, setUploading] = useState(false);

  // External URL state
  const [urlTitle, setUrlTitle] = useState('');
  const [urlType, setUrlType] = useState('image');
  const [mediaUrl, setMediaUrl] = useState('');
  const [addingUrl, setAddingUrl] = useState(false);

  const mediaList = config?.media || [];

  async function handleSaveSettings(e) {
    e.preventDefault();
    setSavingSettings(true);
    onStatus('');
    try {
      await api.adminUpdateMonitorSettings({
        announcementText,
        slideDurationSeconds: Number(slideDuration) || 8,
      });
      onStatus('Monitor announcement and slide timing updated live.');
      await onRefresh();
    } catch (err) {
      onStatus(err.message);
    } finally {
      setSavingSettings(false);
    }
  }

  async function handleUploadFile(e) {
    e.preventDefault();
    if (!selectedFile) return;
    setUploading(true);
    onStatus('');
    try {
      await api.adminUploadMonitorMedia(selectedFile, uploadTitle || selectedFile.name);
      setSelectedFile(null);
      setUploadTitle('');
      onStatus('Media uploaded and pushed live to the TV monitor.');
      await onRefresh();
    } catch (err) {
      onStatus(err.message);
    } finally {
      setUploading(false);
    }
  }

  async function handleAddUrl(e) {
    e.preventDefault();
    setAddingUrl(true);
    onStatus('');
    try {
      await api.adminAddMonitorMediaUrl({
        title: urlTitle,
        mediaType: urlType,
        url: mediaUrl,
      });
      setUrlTitle('');
      setMediaUrl('');
      onStatus('External media added and pushed live to the TV monitor.');
      await onRefresh();
    } catch (err) {
      onStatus(err.message);
    } finally {
      setAddingUrl(false);
    }
  }

  async function handleToggle(item) {
    try {
      await api.adminToggleMonitorMedia(item.id, !item.is_active);
      await onRefresh();
    } catch (err) {
      onStatus(err.message);
    }
  }

  async function handleDelete(item) {
    try {
      await api.adminDeleteMonitorMedia(item.id);
      onStatus(`Deleted "${item.title}" from monitor display.`);
      await onRefresh();
    } catch (err) {
      onStatus(err.message);
    }
  }

  return (
    <div className="space-y-6">
      {/* Live Announcement & Slide Speed Settings */}
      <form
        onSubmit={handleSaveSettings}
        className="rounded-2xl border border-[#DFC98A] bg-[#FDF6DC]/70 p-5"
      >
        <div className="flex items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-bold text-[#761522]">
              TV Monitor Announcement &amp; Cascade Timing
            </h2>
            <p className="text-xs text-[#755A55]">
              Changes broadcast immediately to all open `/monitor` TV displays via Socket.IO.
            </p>
          </div>
          <a
            href="/monitor"
            target="_blank"
            rel="noreferrer"
            className="rounded-xl border border-[#D8B96B] bg-white px-3 py-1.5 text-xs font-bold text-[#761522] hover:bg-[#FBF0C9]"
          >
            Open TV Monitor ↗
          </a>
        </div>

        <div className="mt-4 grid gap-4 sm:grid-cols-12">
          <div className="sm:col-span-9">
            <label className="block text-xs font-semibold text-[#5E161E]">
              Announcement Text
            </label>
            <input
              type="text"
              required
              value={announcementText}
              onChange={(e) => setAnnouncementText(e.target.value)}
              className="mt-1 w-full rounded-xl border border-[#D8B96B] bg-white px-3.5 py-2 text-sm text-[#5E161E]"
            />
          </div>
          <div className="sm:col-span-3">
            <label className="block text-xs font-semibold text-[#5E161E]">
              Slide Duration (sec)
            </label>
            <input
              type="number"
              min={3}
              max={120}
              value={slideDuration}
              onChange={(e) => setSlideDuration(e.target.value)}
              className="mt-1 w-full rounded-xl border border-[#D8B96B] bg-white px-3.5 py-2 text-sm text-[#5E161E]"
            />
          </div>
        </div>

        <div className="mt-4 flex justify-end">
          <button
            type="submit"
            disabled={savingSettings}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#761522] px-4 py-2 text-sm font-semibold text-white hover:bg-[#5E101B] disabled:opacity-60"
          >
            <Save className="h-4 w-4 text-[#F5C16C]" />
            {savingSettings ? 'Saving...' : 'Save Monitor Settings'}
          </button>
        </div>
      </form>

      {/* Add Images or Videos (Upload File OR Add URL) */}
      <div className="grid gap-5 lg:grid-cols-2">
        {/* Upload Local Image/Video */}
        <form
          onSubmit={handleUploadFile}
          className="rounded-2xl border border-[#DFC98A] bg-white p-5 shadow-sm"
        >
          <h3 className="flex items-center gap-2 text-sm font-bold text-[#761522]">
            <Upload className="h-4 w-4 text-[#C49A28]" />
            Upload Image or Video File
          </h3>
          <p className="mt-0.5 text-xs text-[#755A55]">
            Supports JPG, PNG, WebP, GIF, MP4, WebM, OGG (up to 50 MB).
          </p>

          <div className="mt-4 space-y-3">
            <div>
              <label className="block text-xs font-semibold text-[#5E161E]">Title / Caption</label>
              <input
                type="text"
                value={uploadTitle}
                onChange={(e) => setUploadTitle(e.target.value)}
                placeholder="e.g. PESO Mega Job Fair Banner"
                className="mt-1 w-full rounded-xl border border-[#D8B96B] px-3 py-2 text-sm text-[#5E161E]"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-[#5E161E]">Select File</label>
              <input
                type="file"
                required
                accept="image/jpeg,image/png,image/webp,image/gif,video/mp4,video/webm,video/ogg"
                onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                className="mt-1 block w-full rounded-xl border border-dashed border-[#D8B96B] bg-[#FDF6DC]/40 p-2.5 text-xs text-[#5E161E]"
              />
            </div>

            <button
              type="submit"
              disabled={uploading || !selectedFile}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[#761522] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#5E101B] disabled:opacity-60"
            >
              <Upload className="h-4 w-4 text-[#F5C16C]" />
              {uploading ? 'Uploading...' : 'Upload to Monitor'}
            </button>
          </div>
        </form>

        {/* Add Image/Video by URL */}
        <form
          onSubmit={handleAddUrl}
          className="rounded-2xl border border-[#DFC98A] bg-white p-5 shadow-sm"
        >
          <h3 className="flex items-center gap-2 text-sm font-bold text-[#761522]">
            <Link2 className="h-4 w-4 text-[#C49A28]" />
            Add Image or Video via URL
          </h3>
          <p className="mt-0.5 text-xs text-[#755A55]">
            Paste a direct image or MP4/WebM video link to cascade on the monitor.
          </p>

          <div className="mt-4 space-y-3">
            <div className="grid grid-cols-3 gap-2">
              <div className="col-span-2">
                <label className="block text-xs font-semibold text-[#5E161E]">Title</label>
                <input
                  type="text"
                  required
                  value={urlTitle}
                  onChange={(e) => setUrlTitle(e.target.value)}
                  placeholder="e.g. LGU Announcement"
                  className="mt-1 w-full rounded-xl border border-[#D8B96B] px-3 py-2 text-sm text-[#5E161E]"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#5E161E]">Type</label>
                <select
                  value={urlType}
                  onChange={(e) => setUrlType(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[#D8B96B] bg-white px-2.5 py-2 text-sm text-[#5E161E]"
                >
                  <option value="image">Image</option>
                  <option value="video">Video</option>
                </select>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-[#5E161E]">Media URL</label>
              <input
                type="url"
                required
                value={mediaUrl}
                onChange={(e) => setMediaUrl(e.target.value)}
                placeholder="https://example.com/poster.png"
                className="mt-1 w-full rounded-xl border border-[#D8B96B] px-3 py-2 text-sm text-[#5E161E]"
              />
            </div>

            <button
              type="submit"
              disabled={addingUrl}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[#C49A28] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#AE861E] disabled:opacity-60"
            >
              <Link2 className="h-4 w-4" />
              {addingUrl ? 'Adding...' : 'Add Media URL'}
            </button>
          </div>
        </form>
      </div>

      {/* Active & Uploaded Media Library */}
      <div>
        <h3 className="mb-3 text-sm font-bold uppercase tracking-wider text-[#761522]">
          Monitor Media Playlist ({mediaList.length})
        </h3>
        {mediaList.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-[#D8B96B] bg-[#FDF6DC]/40 p-8 text-center text-sm text-[#755A55]">
            No custom images or videos uploaded yet. The monitor will show default PESO announcement slides until you add media above.
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {mediaList.map((item) => (
              <div
                key={item.id}
                className={`overflow-hidden rounded-2xl border bg-white shadow-sm ${
                  item.is_active ? 'border-[#DFC98A]' : 'border-slate-200 opacity-60'
                }`}
              >
                <div className="relative h-36 bg-slate-100">
                  {item.media_type === 'video' ? (
                    <video
                      src={item.url}
                      muted
                      playsInline
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <img
                      src={item.url}
                      alt={item.title}
                      className="h-full w-full object-cover"
                    />
                  )}
                  <span className="absolute left-2 top-2 inline-flex items-center gap-1 rounded-full bg-black/70 px-2.5 py-0.5 text-[10px] font-bold uppercase text-white">
                    {item.media_type === 'video' ? (
                      <Film className="h-3 w-3" />
                    ) : (
                      <ImageIcon className="h-3 w-3" />
                    )}
                    {item.media_type}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-2 p-3">
                  <p className="truncate text-sm font-semibold text-[#5E161E]">{item.title}</p>
                  <div className="flex shrink-0 items-center gap-1">
                    <button
                      type="button"
                      title={item.is_active ? 'Hide from monitor' : 'Show on monitor'}
                      onClick={() => handleToggle(item)}
                      className="rounded-lg border border-[#D8B96B] p-1.5 text-[#761522] hover:bg-[#FDF6DC]"
                    >
                      {item.is_active ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                    </button>
                    <button
                      type="button"
                      title="Delete media"
                      onClick={() => handleDelete(item)}
                      className="rounded-lg border border-rose-200 p-1.5 text-rose-700 hover:bg-rose-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
