import { useState } from 'react';
import { Monitor, Plus, Trash2 } from 'lucide-react';
import { api } from '../services/api.js';

export function AdminCategoriesPanel({ categories, onRefresh, onStatus }) {
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [processingMinutes, setProcessingMinutes] = useState('30');
  const [processingTimeLabel, setProcessingTimeLabel] = useState('');
  const [showOnMonitor, setShowOnMonitor] = useState(true);
  const [saving, setSaving] = useState(false);

  async function handleAdd(e) {
    e.preventDefault();
    setSaving(true);
    onStatus('');
    try {
      await api.adminCreateCategory({
        code,
        name,
        processingMinutes: Number(processingMinutes) || 30,
        processingTimeLabel: processingTimeLabel.trim() || undefined,
        showOnMonitor,
      });
      setCode('');
      setName('');
      setProcessingMinutes('30');
      setProcessingTimeLabel('');
      onStatus(`Added ticketing category "${code.toUpperCase()}".`);
      await onRefresh();
    } catch (err) {
      onStatus(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleToggle(cat, field) {
    try {
      await api.adminUpdateCategory(cat.id, {
        [field === 'is_active' ? 'isActive' : 'showOnMonitor']: !cat[field],
      });
      await onRefresh();
    } catch (err) {
      onStatus(err.message);
    }
  }

  async function handleDelete(cat) {
    try {
      const res = await api.adminDeleteCategory(cat.id);
      onStatus(res.message || `Removed category "${cat.code}".`);
      await onRefresh();
    } catch (err) {
      onStatus(err.message);
    }
  }

  return (
    <div className="space-y-6">
      {/* Add Category Form */}
      <form
        onSubmit={handleAdd}
        className="rounded-2xl border border-[#DFC98A] bg-[#FDF6DC]/70 p-5"
      >
        <h2 className="text-base font-bold text-[#761522]">Add Ticketing Letter Category</h2>
        <p className="mt-0.5 text-xs text-[#755A55]">
          Add new letter prefixes or customize existing PESO service categories as operational needs change.
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-12">
          <div className="sm:col-span-2">
            <label className="block text-xs font-semibold text-[#5E161E]">Letter Code</label>
            <input
              type="text"
              required
              maxLength={5}
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="e.g. A"
              className="mt-1 w-full rounded-xl border border-[#D8B96B] bg-white px-3 py-2 text-sm font-bold uppercase text-[#5E161E]"
            />
          </div>
          <div className="sm:col-span-5">
            <label className="block text-xs font-semibold text-[#5E161E]">Service Name</label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Career Coaching & Counseling"
              className="mt-1 w-full rounded-xl border border-[#D8B96B] bg-white px-3 py-2 text-sm text-[#5E161E]"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs font-semibold text-[#5E161E]">Minutes</label>
            <input
              type="number"
              min={1}
              max={1440}
              value={processingMinutes}
              onChange={(e) => setProcessingMinutes(e.target.value)}
              className="mt-1 w-full rounded-xl border border-[#D8B96B] bg-white px-3 py-2 text-sm text-[#5E161E]"
            />
          </div>
          <div className="sm:col-span-3">
            <label className="block text-xs font-semibold text-[#5E161E]">
              Display Time (optional)
            </label>
            <input
              type="text"
              value={processingTimeLabel}
              onChange={(e) => setProcessingTimeLabel(e.target.value)}
              placeholder="e.g. 1 hour, 30 minutes"
              className="mt-1 w-full rounded-xl border border-[#D8B96B] bg-white px-3 py-2 text-sm text-[#5E161E]"
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex items-center gap-2 text-xs font-semibold text-[#5E161E]">
            <input
              type="checkbox"
              checked={showOnMonitor}
              onChange={(e) => setShowOnMonitor(e.target.checked)}
              className="h-4 w-4 accent-[#761522]"
            />
            Show this category card on the Public TV Monitor
          </label>

          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#761522] px-4 py-2 text-sm font-semibold text-white hover:bg-[#5E101B] disabled:opacity-60"
          >
            <Plus className="h-4 w-4 text-[#F5C16C]" />
            {saving ? 'Adding...' : 'Add Category'}
          </button>
        </div>
      </form>

      {/* Existing Categories Table */}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="bg-[#761522] text-[#F5C16C]">
              <th className="px-4 py-3 text-sm font-bold">Letter</th>
              <th className="px-4 py-3 text-sm font-bold">PESO Transaction</th>
              <th className="px-4 py-3 text-sm font-bold">Processing Time</th>
              <th className="px-4 py-3 text-center text-sm font-bold">TV Monitor</th>
              <th className="px-4 py-3 text-center text-sm font-bold">Active</th>
              <th className="px-4 py-3 text-right text-sm font-bold">Remove</th>
            </tr>
          </thead>
          <tbody>
            {categories.map((cat) => (
              <tr
                key={cat.id}
                className={`border-b border-[#D8B96B] ${
                  cat.is_active ? 'bg-white' : 'bg-slate-50 opacity-60'
                }`}
              >
                <td className="px-4 py-3">
                  <span className="rounded bg-[#761522] px-2.5 py-1 text-sm font-bold text-[#F5C16C]">
                    {cat.code}
                  </span>
                </td>
                <td className="px-4 py-3 text-sm font-semibold text-[#5E161E]">{cat.name}</td>
                <td className="px-4 py-3 text-sm text-[#755A55]">{cat.processing_time_label}</td>
                <td className="px-4 py-3 text-center">
                  <button
                    type="button"
                    onClick={() => handleToggle(cat, 'show_on_monitor')}
                    className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-bold ${
                      cat.show_on_monitor
                        ? 'bg-[#0D4A27] text-white'
                        : 'border border-[#D8B96B] bg-white text-[#755A55]'
                    }`}
                  >
                    <Monitor className="h-3 w-3" />
                    {cat.show_on_monitor ? 'Shown' : 'Hidden'}
                  </button>
                </td>
                <td className="px-4 py-3 text-center">
                  <button
                    type="button"
                    onClick={() => handleToggle(cat, 'is_active')}
                    className={`rounded-full px-3 py-1 text-xs font-bold ${
                      cat.is_active
                        ? 'bg-[#C49A28] text-white'
                        : 'border border-slate-300 bg-white text-slate-500'
                    }`}
                  >
                    {cat.is_active ? 'Active' : 'Inactive'}
                  </button>
                </td>
                <td className="px-4 py-3 text-right">
                  <button
                    type="button"
                    title="Delete or deactivate category"
                    onClick={() => handleDelete(cat)}
                    className="rounded-lg border border-rose-200 bg-white p-1.5 text-rose-700 hover:bg-rose-50"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
