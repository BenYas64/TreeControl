#!/bin/bash
# Stops the web app (lights off) so your Tree Scripts can use the LEDs.
# ./deploy.sh or: ssh benspi3@BensPi3.local "sudo systemctl start treecontrol" to bring it back.
ssh benspi3@BensPi3.local "sudo systemctl stop treecontrol" && echo "TreeControl stopped."
