# -*- mode: ruby -*-
# vi: set ft=ruby :

Vagrant.configure("2") do |config|
  config.vm.box = "generic/ubuntu2204"
  config.vm.hostname = "mailinabox.lan"
  config.vm.network "private_network", ip: "192.168.57.4"

  # Use rsync instead of NFS so libvirt syncs /vagrant without extra host setup
  config.vm.synced_folder ".", "/vagrant", type: "rsync"

  # Allocate 2GB RAM and 2 CPUs for smooth Mail-in-a-Box operation
  config.vm.provider :libvirt do |lv|
    lv.memory = 2048
    lv.cpus = 2
  end

  config.vm.provision :shell, :inline => <<-SH
    export NONINTERACTIVE=1
    export PUBLIC_IP="192.168.57.4"
    export PUBLIC_IPV6=auto
    export PRIMARY_HOSTNAME="box.mailinabox.lan"
    export SKIP_NETWORK_CHECKS=1

    # Start the setup script automatically
    cd /vagrant
    setup/start.sh
  SH
end
