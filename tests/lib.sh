# Sourced by the scripts: the settings, and sw() to run a command on the switch
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ -f "$HERE/env.sh" ] || { echo "copy $HERE/env.sh.example to env.sh and adjust it" >&2; exit 2; }
. "$HERE/env.sh"
export SW_HOST SW_USER SW_PASS SRC_IF DST_IF SW_PORT SW_BRIDGE IPERF3 PKTWYRM PW_PORTS

SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=10"

sw() {
	if [ -n "$SW_PASS" ]; then
		SSHPASS=$SW_PASS sshpass -e ssh $SSH_OPTS "${SW_USER:-root}@$SW_HOST" "$@"
	else
		ssh $SSH_OPTS "${SW_USER:-root}@$SW_HOST" "$@"
	fi
}

# sw_put <local file> <remote path>
sw_put() {
	sw "cat > $2" < "$1"
}

ns() {
	local n=$1; shift
	sudo -n ip netns exec "$n" "$@"
}
