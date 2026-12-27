        async function _lastfmPost(action, body) {
          var error = document.getElementById('lastfm-error');
          if (error) error.textContent = '';
          try {
            var res = await fetch('/api/lastfm/' + action, {
              method: 'POST',
              credentials: 'same-origin',
              headers: {'Content-Type': 'application/json', 'X-CSRF-Token': window.__CSRF || ''},
              body: JSON.stringify(body || {})
            });
            var reply = await res.json();
            if (reply.ok) return reply;
            if (error) error.textContent = reply.error || 'Could not save';
          } catch (e) {
            if (error) error.textContent = 'Could not reach autostream';
          }
          return null;
        }
        async function _lastfmPostAndRedraw(action, body) {
          if (!await _lastfmPost(action, body)) return;
          await _setupFetchPanelBody('lastfm');
          _initLastfmCard();
        }
        async function _initLastfmCard() {
          var card = document.getElementById('lastfm-profile');
          if (!card) return;
          var reply = null;
          try {
            reply = await (await fetch('/api/lastfm/profile', {cache: 'no-store', credentials: 'same-origin'})).json();
          } catch (e) { /* the name and the link are enough */ }
          if (!reply || !reply.ok) return;
          document.getElementById('lastfm-plays').textContent = reply.plays.toLocaleString() + ' scrobbles';
          if (!reply.picture) return;
          var picture = card.querySelector('img');
          picture.src = reply.picture;
          picture.hidden = false;
        }
        function lastfmSaveApplication() {
          _lastfmPostAndRedraw('application', {
            api_key: document.getElementById('lastfm_api_key').value,
            shared_secret: document.getElementById('lastfm_shared_secret').value
          });
        }
        function lastfmForgetApplication() {
          if (confirm('Remove the Last.fm API key?')) _lastfmPostAndRedraw('application/forget');
        }
        async function lastfmConnect() {
          var reply = await _lastfmPost('connect', {origin: location.origin});
          if (reply) location.href = reply.url;
        }
        function lastfmSetEnabled(enabled) {
          _lastfmPost('enabled', {enabled: enabled});
        }
        function lastfmDisconnect() {
          if (confirm('Disconnect Last.fm?')) _lastfmPostAndRedraw('disconnect');
        }
