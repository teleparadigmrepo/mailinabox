<!-- Install Vagrant -->
VER="2.4.9"
HOST="https://releases.hashicorp.com"
curl -fLO "$HOST/vagrant/$VER/vagrant_${VER}-1_amd64.deb"
sudo dpkg -i "vagrant_${VER}-1_amd64.deb"
vagrant --version

<!-- Run vagrant up... If you got errors then do the following based on errors -->

<!-- This will stops the docker desktop -->
sudo modprobe -r kvm_intel kvm 

<!-- Loads the ubuntu 22.04 into the virtual machine -->
vagrant up

<!-- Stops the VM -->
vagrant halt

<!-- Reload the KVM module -->
sudo modprobe kvm_intel



<!-- To run MIAB and Docker at the same time -->
<!-- Run Both at the Same Time (Switch Vagrant to KVM/libvirt) -->
sudo apt update && sudo apt install -y qemu-kvm libvirt-daemon-system libvirt-clients bridge-utils virt-manager libvirt-dev
vagrant plugin install vagrant-libvirt

<!-- Install if needed -->
sudo apt install libvirt-dev

vagrant up --provider=libvirt

<!-- To destroy running vagrant -->
vagrant destroy -f


sudo apt update && sudo apt install -y qemu-kvm libvirt-daemon-system libvirt-clients bridge-utils libvirt-dev ruby-dev build-essential

sudo apt update
sudo apt --fix-broken install -y
sudo apt install -y libvirt-daemon-system qemu-kvm libvirt-clients bridge-utils

<!-- changed the network in the vagrant file -->
<!-- to start the vagrant with libvirt -->
vagrant up --provider=libvirt


<!-- fix issues if any -->

<!-- FAILED: add-apt-repository -y ppa:duplicity-team/duplicity-release-git
    default: -----------------------------------------
    default: Traceback (most recent call last):
    default:   File "/usr/lib/python3/dist-packages/httplib2/__init__.py", line 1363, in _conn_request
    default:     conn.connect()
    default:   File "/usr/lib/python3/dist-packages/httplib2/__init__.py", line 1139, in connect
    default:     address_info = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    default:   File "/usr/lib/python3.10/socket.py", line 955, in getaddrinfo
    default:     for res in _socket.getaddrinfo(host, port, family, type, proto, flags):
    default: socket.gaierror: [Errno -3] Temporary failure in name resolution -->

vagrant ssh

[fog][WARNING] Unrecognized arguments: libvirt_ip_command
vagrant@box:~$ ping -c 2 1.1.1.1
PING 1.1.1.1 (1.1.1.1) 56(84) bytes of data.
64 bytes from 1.1.1.1: icmp_seq=1 ttl=58 time=2.56 ms
64 bytes from 1.1.1.1: icmp_seq=2 ttl=58 time=2.95 ms

--- 1.1.1.1 ping statistics ---
2 packets transmitted, 2 received, 0% packet loss, time 1002ms
rtt min/avg/max/mdev = 2.556/2.754/2.952/0.198 ms

vagrant@box:~$ sudo rm -f /etc/resolv.conf

vagrant@box:~$ echo -e "nameserver 1.1.1.1\nnameserver 8.8.8.8" | sudo tee /etc/resolv.conf
nameserver 1.1.1.1
nameserver 8.8.8.8

vagrant@box:~$ exit
logout
Connection to 192.168.121.28 closed.

=>mailinabox$ sudo iptables -I DOCKER-USER -i virbr+ -j ACCEPT

=>mailinabox$ sudo iptables -I DOCKER-USER -o virbr+ -m state --state RELATED,ESTABLISHED -j ACCEPT






=>mailinabox$ vagrant ssh
[fog][WARNING] Unrecognized arguments: libvirt_ip_command
Last login: Wed Nov 25 05:26:03 2026 from 192.168.121.1

vagrant@box:~$ sudo iptables -I DOCKER-USER -i virbr+ -j ACCEPT
sudo iptables -I DOCKER-USER -o virbr+ -m state --state RELATED,ESTABLISHED -j ACCEPT

vagrant@box:~$ ping -c 2 api.launchpad.net
PING api.launchpad.net (185.125.189.224) 56(84) bytes of data.
64 bytes from api.launchpad.net (185.125.189.224): icmp_seq=1 ttl=52 time=153 ms
64 bytes from api.launchpad.net (185.125.189.224): icmp_seq=2 ttl=52 time=151 ms

--- api.launchpad.net ping statistics ---
2 packets transmitted, 2 received, 0% packet loss, time 1001ms
rtt min/avg/max/mdev = 151.079/151.948/152.817/0.869 ms

vagrant@box:~$ exit
logout
Connection to 192.168.121.28 closed.

=>mailinabox$ vagrant provision


vagrant ssh

echo "127.0.1.1 box.mailinabox.lan box" | sudo tee -a /etc/hosts

=>mailinabox$ vagrant provision

The SSH command responded with a non-zero exit status. Vagrant
assumes that this means the command failed. The output for this command
should be in the log above. Please read the output to determine what
went wrong.

vagrant ssh

sudo SKIP_NETWORK_CHECKS=1 mailinabox



sudo systemctl restart nsd

sudo systemctl status nsd --no-pager

Job for nsd.service failed because the control process exited with error code.
See "systemctl status nsd.service" and "journalctl -xeu nsd.service" for details.
● nsd.service - Name Server Daemon
     Loaded: loaded (/lib/systemd/system/nsd.service; enabled; vendor preset: enabled)
     Active: activating (auto-restart) (Result: exit-code) since Wed 2026-11-25 05:40:36 UTC; 23ms ago
       Docs: man:nsd(8)
    Process: 70163 ExecStart=/usr/sbin/nsd -d -P  (code=exited, status=1/FAILURE)
   Main PID: 70163 (code=exited, status=1/FAILURE)
        CPU: 32ms

Nov 25 05:40:36 box.mailinabox.lan systemd[1]: Failed to start Name Server Daemon.

sudo journalctl -u nsd -n 20 --no-pager
sudo nsd-checkconf /etc/nsd/nsd.conf
ip -4 addr

sudo sed -i '/disable_ipv6/d' /etc/sysctl.conf /etc/sysctl.d/*.conf 2>/dev/null
echo -e "net.ipv6.conf.all.disable_ipv6 = 0\nnet.ipv6.conf.default.disable_ipv6 = 0\nnet.ipv6.conf.lo.disable_ipv6 = 0" | sudo tee /etc/sysctl.d/99-enable-ipv6.conf
sudo sysctl --system

ip -6 addr show lo


sudo systemctl reset-failed nsd
sudo systemctl restart nsd mailinabox
sudo systemctl status nsd --no-pager

cd /vagrant
sudo NONINTERACTIVE=1 PUBLIC_IP="192.168.57.4" PRIMARY_HOSTNAME="box.mailinabox.lan" SKIP_NETWORK_CHECKS=1 setup/start.sh

<!-- This will make the me user admin -->
sudo management/cli.py user make-admin me@box.mailinabox.lan



<!-- add user to these groups -->
getent group libvirt
getent group kvm



sudo sysctl net.ipv6.conf.lo.disable_ipv6
net.ipv6.conf.lo.disable_ipv6 = 1
vagrant@box:/$ sudo sysctl -w net.ipv6.conf.lo.disable_ipv6=0
net.ipv6.conf.lo.disable_ipv6 = 0
vagrant@box:/$ ip -6 addr show lo
1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN group default qlen 1000
    inet6 ::1/128 scope host 
       valid_lft forever preferred_lft forever
vagrant@box:/$ sudo ip -6 addr add ::1/128 dev lo
RTNETLINK answers: File exists
vagrant@box:/$ sudo systemctl reset-failed nsd
sudo systemctl restart nsd
sudo systemctl status nsd --no-pager
● nsd.service - Name Server Daemon
     Loaded: loaded (/lib/systemd/system/nsd.service; enabled; vendor preset: enabled)
     Active: active (running) since Mon 2026-12-21 11:00:44 UTC; 10ms ago
       Docs: man:nsd(8)
   Main PID: 101411 (nsd: xfrd)
      Tasks: 3 (limit: 2220)
     Memory: 117.5M
        CPU: 84ms
     CGroup: /system.slice/nsd.service
             ├─101411 /usr/sbin/nsd -d -P ""
             ├─101412 /usr/sbin/nsd -d -P ""
             └─101413 /usr/sbin/nsd -d -P ""

Dec 21 11:00:44 box.mailinabox.lan systemd[1]: Starting Name Server Daemon...
Dec 21 11:00:44 box.mailinabox.lan nsd[101411]: [2026-12-21 11:00:44.119] nsd[101411]: error: Cannot open /var/log/nsd.log for appending (Read-only file system)…ng to stderr
Dec 21 11:00:44 box.mailinabox.lan nsd[101411]: [2026-12-21 11:00:44.119] nsd[101411]: notice: nsd starting (NSD 4.3.9)
Dec 21 11:00:44 box.mailinabox.lan nsd[101412]: [2026-12-21 11:00:44.154] nsd[101412]: notice: nsd started (NSD 4.3.9), pid 101411
Dec 21 11:00:44 box.mailinabox.lan systemd[1]: Started Name Server Daemon.
Hint: Some lines were ellipsized, use -l to show in full.