(function () {
  'use strict';

  var MODAL = { dialog: 'app-modal', title: 'modal-title', body: 'modal-body' };

  function openModal(url, title) {
    var dialog = document.getElementById(MODAL.dialog);
    if (!dialog) return;
    var titleEl = document.getElementById(MODAL.title);
    var body = document.getElementById(MODAL.body);
    if (titleEl) titleEl.textContent = title || '详情';
    if (body) body.innerHTML = '<div class="modal-loading">加载中…</div>';
    if (!dialog.open) dialog.showModal();
    if (url && window.htmx) {
      window.htmx.ajax('GET', url, { target: '#' + MODAL.body, swap: 'innerHTML' });
    }
  }

  function closeModal() {
    var dialog = document.getElementById(MODAL.dialog);
    if (dialog && dialog.open) dialog.close();
  }

  window.AppModal = {
    open: function (url, title) { openModal(url, title); },
    close: function () { closeModal(); }
  };

  document.addEventListener('click', function (event) {
    var trigger = event.target.closest('[data-modal-url]');
    if (trigger) {
      event.preventDefault();
      openModal(trigger.dataset.modalUrl, trigger.dataset.modalTitle);
      return;
    }
    var card = event.target.closest('[data-detail-url]');
    if (card && !event.target.closest('a, button, form, input, select, textarea, label')) {
      event.preventDefault();
      openModal(card.dataset.detailUrl, card.dataset.detailTitle || '详情');
      return;
    }
    var nav = event.target.closest('[data-nav-url]');
    if (nav && !event.target.closest('a, button, form, input, select, textarea, label')) {
      event.preventDefault();
      window.location.href = nav.dataset.navUrl;
      return;
    }
    if (event.target.closest('[data-modal-close]')) closeModal();
  });

  document.addEventListener('DOMContentLoaded', function () {
    var dialog = document.getElementById(MODAL.dialog);
    if (!dialog) return;
    dialog.addEventListener('click', function (event) {
      if (event.target === dialog) closeModal();
    });
    dialog.addEventListener('close', function () {
      var body = document.getElementById(MODAL.body);
      if (body) body.innerHTML = '';
    });
  });

  document.body.addEventListener('modal:close', function () { closeModal(); });

  document.body.addEventListener('list:refresh', function () {
    var el = document.querySelector('[data-refresh-url]');
    if (el && window.htmx) {
      window.htmx.ajax('GET', el.dataset.refreshUrl, { target: '#' + el.id, swap: 'outerHTML' });
    }
  });

  function syncInputFiles(input, files) {
    var transfer = new DataTransfer();
    files.forEach(function (file) { transfer.items.add(file); });
    input.files = transfer.files;
    input._previewFiles = files;
  }

  function renderImagePreview(input, preview, files) {
    preview.innerHTML = '';
    files.forEach(function (file, index) {
      if (!file.type || file.type.indexOf('image/') !== 0) return;
      var wrap = document.createElement('span');
      wrap.className = 'image-preview-item';
      var img = document.createElement('img');
      img.className = 'image-thumb';
      var remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'image-preview-remove';
      remove.setAttribute('aria-label', '移除图片');
      remove.textContent = '×';
      remove.addEventListener('click', function () {
        var next = files.slice();
        next.splice(index, 1);
        syncInputFiles(input, next);
        renderImagePreview(input, preview, next);
      });
      var reader = new FileReader();
      reader.onload = function () { img.src = reader.result; };
      reader.readAsDataURL(file);
      wrap.appendChild(img);
      wrap.appendChild(remove);
      preview.appendChild(wrap);
    });
  }

  document.addEventListener('change', function (event) {
    var input = event.target.closest('[data-image-input]');
    if (!input) return;
    var preview = document.querySelector(input.dataset.imageInput);
    if (!preview) return;
    var files = Array.prototype.slice.call(input.files || []);
    input._previewFiles = files;
    renderImagePreview(input, preview, files);
  });

  document.addEventListener('alpine:init', function () {
    Alpine.data('tagPicker', function (initial, existing, colors, multiple) {
      return {
        tags: (initial || '').split(',').map(function (tag) { return tag.trim(); }).filter(Boolean),
        draft: '',
        open: false,
        multiple: !!multiple,
        existing: existing || [],
        colors: colors || {},
        colorFor: function (tag) {
          return this.colors[(tag || '').toLowerCase()] || '#A9C7E8';
        },
        get suggestions() {
          var self = this;
          var query = this.draft.trim().toLowerCase();
          return this.existing.filter(function (tag) {
            if (self.tags.indexOf(tag) !== -1) return false;
            return !query || tag.toLowerCase().indexOf(query) !== -1;
          });
        },
        add: function () {
          var tag = this.draft.trim();
          if (tag && this.multiple) {
            if (this.tags.indexOf(tag) === -1) this.tags.push(tag);
          } else if (tag) {
            this.tags = [tag];
          }
          this.draft = '';
          if (!this.multiple) this.open = false;
        },
        remove: function (tag) {
          this.tags = this.tags.filter(function (item) { return item !== tag; });
        },
        pick: function (tag) {
          if (this.multiple) {
            if (this.tags.indexOf(tag) === -1) this.tags.push(tag);
          } else {
            this.tags = [tag];
          }
          this.draft = '';
          if (!this.multiple) this.open = false;
        }
      };
    });

    Alpine.data('agentChat', function () {
      return {
        messages: [],
        input: '',
        loading: false,
        error: '',
        init: function () {
          try {
            var saved = JSON.parse(localStorage.getItem('agent-chat-history') || '[]');
            if (Array.isArray(saved)) this.messages = saved.slice(-20);
          } catch (e) {
            this.messages = [];
          }
          var self = this;
          this.$nextTick(function () { self.scrollToBottom(); });
        },
        save: function () {
          try {
            localStorage.setItem(
              'agent-chat-history',
              JSON.stringify(this.messages.slice(-20))
            );
          } catch (e) {
            // 隐私模式下 localStorage 可能不可用，忽略即可
          }
        },
        scrollToBottom: function () {
          var el = this.$refs.messages;
          if (el) el.scrollTop = el.scrollHeight;
        },
        send: function () {
          var text = this.input.trim();
          if (!text || this.loading) return;
          this.error = '';
          this.messages.push({ role: 'user', content: text });
          this.input = '';
          this.loading = true;
          this.save();

          var self = this;
          this.$nextTick(function () { self.scrollToBottom(); });
          var history = this.messages
            .filter(function (message) {
              return message.role !== 'assistant' || message.source !== 'fallback';
            })
            .slice(-12)
            .map(function (message) {
              return { role: message.role, content: message.content };
            });

          fetch('/api/v1/agent/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ messages: history })
          })
            .then(function (response) { return response.json(); })
            .then(function (payload) {
              if (!payload.ok) throw new Error(payload.message || '请求失败');
              self.messages.push({
                role: 'assistant',
                content: payload.data.answer,
                source: payload.data.source
              });
              self.save();
              self.$nextTick(function () { self.scrollToBottom(); });
            })
            .catch(function (err) {
              self.error = err.message || '请求失败，请稍后重试';
            })
            .finally(function () {
              self.loading = false;
            });
        },
        clear: function () {
          this.messages = [];
          this.input = '';
          this.error = '';
          try {
            localStorage.removeItem('agent-chat-history');
          } catch (e) {
            // 忽略隐私模式下的存储异常
          }
        }
      };
    });

    Alpine.data('urlList', function (initial) {
      var urls = Array.isArray(initial) ? initial.slice() : [];
      if (!urls.length) urls = [''];
      return {
        urls: urls,
        add: function () { this.urls.push(''); },
        remove: function (index) {
          this.urls.splice(index, 1);
          if (!this.urls.length) this.urls.push('');
        }
      };
    });

    Alpine.data('journeyCosts', function (initial) {
      var costs = initial || {};
      return {
        transport: Number(costs.transport) || 0,
        lodging: Number(costs.lodging) || 0,
        food: Number(costs.food) || 0,
        other: Number(costs.other) || 0,
        get total() {
          return this.transport + this.lodging + this.food + this.other;
        }
      };
    });

    Alpine.data('journeyPlaces', function () {
      return {
        open: false,
        query: '',
        matches: function (name) {
          var query = this.query.trim().toLowerCase();
          return !query || (name || '').toLowerCase().indexOf(query) !== -1;
        }
      };
    });
  });
})();
