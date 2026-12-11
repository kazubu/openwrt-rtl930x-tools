'use strict';
'require view';
'require fs';
'require poll';
'require ui';
'require dom';

var CMD = '/usr/sbin/asic-status';
var FDB_MAX_ROWS = 1000;

function query(sections) {
	return fs.exec_direct(CMD, [ 'json' ].concat(sections), 'json').catch(function(err) {
		var res = {};

		sections.forEach(function(s) {
			res[s] = { error: err.message || String(err) };
		});

		return res;
	});
}

function col(sec, name) {
	return sec.cols.indexOf(name);
}

function strong(text) {
	return E('strong', {}, text);
}

/* Rows of a usage section: a bar for what has a size, parts of a row indented */
function decorateUsage(sec) {
	var cu = col(sec, 'USED'), cs = col(sec, 'SIZE'), cp = col(sec, 'USE%');

	return sec.rows.map(function(row) {
		var out = row.slice(), used = +row[cu], size = +row[cs];

		if (row[0].indexOf('  ') == 0)
			out[0] = E('span', { 'style': 'padding-left:1.5em' }, row[0].trim());

		if (size > 0) {
			var pct = Math.min(100, used * 100 / size);

			out[cp] = E('div', { 'class': 'cbi-progressbar', 'title': '%d / %d (%s%%)'.format(used, size, row[cp]) },
				E('div', { 'style': 'width:%.1f%%'.format(pct) }));
		}
		else {
			out[cs] = '';
			out[cp] = '';
		}

		return out;
	});
}

function decorateRoutes(sec) {
	var c_act = col(sec, 'ACTION'), c_hit = col(sec, 'HIT');

	return sec.rows.map(function(row) {
		var r = row.slice();

		if (c_act >= 0 && r[c_act] == 'fwd')
			r[c_act] = strong('fwd');

		if (c_hit >= 0)
			r[c_hit] = (r[c_hit] == '1') ? strong(_('yes')) : _('no');

		return r;
	});
}

function onlyType(sec, prefix) {
	var c = col(sec, 'TYPE');

	return Object.assign({}, sec, {
		rows: sec.rows.filter(function(r) { return c < 0 || r[c].indexOf(prefix) == 0; })
	});
}

function activeNexthops(sec, routes) {
	var c = col(sec, 'NH_ID'), c_act = col(routes, 'ACTION'), c_nh = col(routes, 'NH_ID');
	var used = {};

	routes.rows.forEach(function(r) {
		if (r[c_act] == 'fwd')
			used[r[c_nh]] = true;
	});

	return Object.assign({}, sec, {
		rows: sec.rows.filter(function(r) { return c < 0 || used[r[c]]; })
	});
}

function routeSummary(sec) {
	var c_act = col(sec, 'ACTION'), c_type = col(sec, 'TYPE'), c_tbl = col(sec, 'TABLE');
	var n = { ip4: 0, ip6: 0, fwd: 0, host: 0, prefix: 0 };

	sec.rows.forEach(function(r) {
		if (r[c_type].indexOf('ip4') == 0) n.ip4++;
		if (r[c_type].indexOf('ip6') == 0) n.ip6++;
		if (r[c_act] == 'fwd') n.fwd++;
		if (r[c_tbl] == 'host') n.host++;
		if (r[c_tbl] == 'prefix') n.prefix++;
	});

	return _('%d entries in hardware (%d IPv4, %d IPv6; %d host table, %d prefix table), %d forwarded by the ASIC, %d trapped to the CPU or dropped.')
		.format(sec.rows.length, n.ip4, n.ip6, n.host, n.prefix, n.fwd, sec.rows.length - n.fwd);
}

return view.extend({
	boxes: {},

	box: function(id, placeholder) {
		return (this.boxes[id] = E('div', {}, placeholder
			? E('em', {}, placeholder)
			: E('em', { 'class': 'spinning' }, _('Loading…'))));
	},

	fill: function(id, sec, rows, note) {
		var box = this.boxes[id];

		if (!box)
			return;

		if (!sec || sec.error) {
			dom.content(box, E('em', {}, sec ? sec.error : _('No data')));
			return;
		}

		var table = E('table', { 'class': 'table' }, [
			E('tr', { 'class': 'tr table-titles' }, sec.cols.map(function(c) {
				return E('th', { 'class': 'th' }, c);
			}))
		]);

		cbi_update_table(table, rows || sec.rows, E('em', {}, _('No entries')));
		dom.content(box, note ? [ E('p', {}, note), table ] : table);
	},

	updateL3: function(data) {
		var routes = data.routes, nh = data.nexthops;

		if (routes && !routes.error) {
			var v4 = onlyType(routes, 'ip4'), v6 = onlyType(routes, 'ip6');

			dom.content(this.summary, routeSummary(routes));
			this.fill('routes4', v4, decorateRoutes(v4));
			this.fill('routes6', v6, decorateRoutes(v6));
		}
		else {
			dom.content(this.summary, '');
			this.fill('routes4', routes);
			this.fill('routes6', routes);
		}

		this.fill('nexthops', (nh && !nh.error && routes && !routes.error) ? activeNexthops(nh, routes) : nh);
		this.fill('macs', data.macs);
		this.fill('vlans', data.vlans);
		this.fill('acl', data.acl);
		this.fill('scale', data.scale, (data.scale && !data.scale.error) ? decorateUsage(data.scale) : null);
	},

	updateFdb: function(data) {
		var sec = data.fdb;

		if (sec && !sec.error && sec.rows.length > FDB_MAX_ROWS)
			this.fill('fdb', sec, sec.rows.slice(0, FDB_MAX_ROWS),
				_('Showing the first %d of %d entries.').format(FDB_MAX_ROWS, sec.rows.length));
		else if (sec && !sec.error)
			this.fill('fdb', sec, null, _('%d entries.').format(sec.rows.length));
		else
			this.fill('fdb', sec);
	},

	updateDrops: function(data) {
		var sec = data.drops;

		if (sec && !sec.error) {
			var nonzero = sec.rows.filter(function(r) { return r[1] != '0'; });

			this.fill('drops', sec, nonzero,
				_('%d of %d counters are non-zero. Read at %s.').format(nonzero.length, sec.rows.length, new Date().toLocaleTimeString()));
		}
		else {
			this.fill('drops', sec);
		}
	},

	handleClearHits: function() {
		return fs.exec_direct(CMD, [ 'clear-hits' ]).then(L.bind(function() {
			return query([ 'routes', 'nexthops', 'macs', 'vlans', 'acl', 'scale' ]).then(L.bind(this.updateL3, this));
		}, this)).catch(function(err) {
			ui.addNotification(null, E('p', {}, _('Unable to clear the hit bits: %s').format(err.message)));
		});
	},

	handleReadFdb: function() {
		return query([ 'fdb' ]).then(L.bind(this.updateFdb, this));
	},

	handleReadDrops: function() {
		return query([ 'drops' ]).then(L.bind(this.updateDrops, this));
	},

	load: function() {
		return query([ 'routes', 'nexthops', 'macs', 'vlans', 'acl', 'scale' ]);
	},

	render: function(data) {
		this.summary = E('p', {});

		var tabs = E('div', {}, [
			E('div', { 'class': 'cbi-section', 'data-tab': 'scale', 'data-tab-title': _('Usage') }, [
				E('p', {}, _('How much of each hardware table is in use. A route or rule that finds no room is handled by the CPU instead. Rows without a size share the table of the row above them.')),
				this.box('scale')
			]),
			E('div', { 'class': 'cbi-section', 'data-tab': 'routes4', 'data-tab-title': _('IPv4 routes') }, [
				this.box('routes4')
			]),
			E('div', { 'class': 'cbi-section', 'data-tab': 'routes6', 'data-tab-title': _('IPv6 routes') }, [
				this.box('routes6')
			]),
			E('div', { 'class': 'cbi-section', 'data-tab': 'nexthops', 'data-tab-title': _('Next hops') }, [
				E('p', {}, _('Next hop entries that forwarded routes point at, with the egress VLAN, source MAC and the L2 entry (port and destination MAC) they resolve to.')),
				this.box('nexthops'),
				E('h3', {}, _('Router MACs')),
				E('p', {}, _('Packets addressed to one of these MAC addresses enter the hardware route lookup.')),
				this.box('macs')
			]),
			E('div', { 'class': 'cbi-section', 'data-tab': 'acl', 'data-tab-title': _('ACL') }, [
				E('p', {}, _('Rules offloaded from tc flower or an nftables offload chain, in the order the hardware matches them: the first matching rule decides. PORT "any" with a VLAN and a destination MAC is a router ACL, PORT "any" without a MAC a VLAN ACL. VLAN "out:" is a router ACL on what is routed into that VLAN.')),
				this.box('acl')
			]),
			E('div', { 'class': 'cbi-section', 'data-tab': 'vlans', 'data-tab-title': _('VLANs') }, [
				this.box('vlans')
			]),
			E('div', { 'class': 'cbi-section', 'data-tab': 'fdb', 'data-tab-title': _('L2 table') }, [
				E('p', {}, [
					E('button', { 'class': 'btn cbi-button', 'click': ui.createHandlerFn(this, 'handleReadFdb') }, _('Read L2 table')),
					' ',
					_('Reading sweeps the whole hardware table, so it is not refreshed automatically.')
				]),
				this.box('fdb', _('Not read yet.'))
			]),
			E('div', { 'class': 'cbi-section', 'data-tab': 'drops', 'data-tab-title': _('Drop counters') }, [
				E('p', {}, [
					E('button', { 'class': 'btn cbi-button', 'click': ui.createHandlerFn(this, 'handleReadDrops') }, _('Read drop counters')),
					' ',
					_('Reading the counters resets them in the hardware, so they are only read on request.')
				]),
				this.box('drops', _('Not read yet.'))
			])
		]);

		var view = E([], [
			E('h2', {}, _('Switch ASIC')),
			E('div', { 'class': 'cbi-map-descr' }, _('State of the switch hardware tables as read from the chip. Routes with action "fwd" are forwarded by the ASIC without the CPU; HIT shows whether the hardware has used an entry since the hit bits were last cleared.')),
			E('p', {}, [
				this.summary
			]),
			E('p', {}, [
				E('button', { 'class': 'btn cbi-button', 'click': ui.createHandlerFn(this, 'handleClearHits') }, _('Clear hit bits'))
			]),
			tabs
		]);

		ui.tabs.initTabGroup(tabs.childNodes);

		this.updateL3(data);

		poll.add(L.bind(function() {
			return query([ 'routes', 'nexthops', 'macs', 'vlans', 'acl', 'scale' ]).then(L.bind(this.updateL3, this));
		}, this), 5);

		return view;
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
