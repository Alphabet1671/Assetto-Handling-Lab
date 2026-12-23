function plot_run(file)
% Example: plot_run("runs/my_test.mat")
s = load(file,'lua');
wheels = {'FL','FR','RL','RR'};
signals = {'fx','fy','load','mz','slipAngle','suspensionTravel'};
labels = {'Fx (N)','Fy (N)','Load (N)','Mz (Nm)','Slip angle (deg)','Suspension travel (m)'};
t = double(s.lua.elapsed_ns)*1e-9;
figure
tiledlayout(3,2)
for j = 1:numel(signals)
    nexttile
    hold on
    for i = 1:numel(wheels)
        name = [wheels{i} '.' signals{j}];
        col = find(strcmp(s.lua.names,name),1);
        assert(~isempty(col),'Missing channel %s',name)
        plot(t,s.lua.data(:,col),'DisplayName',wheels{i})
    end
    grid on
    ylabel(labels{j})
    if j == 1
        legend('Location','best','NumColumns',4)
    end
    if j >= 5
        xlabel('Acquisition time (s)')
    end
end
end
