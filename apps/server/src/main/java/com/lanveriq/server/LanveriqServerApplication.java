package com.lanveriq.server;

import com.lanveriq.server.enrollment.DevelopmentEnrollmentCloseRunner;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class LanveriqServerApplication {

    public static void main(String[] args) {
        var application=new SpringApplication(LanveriqServerApplication.class);
        application.addInitializers(context ->
                DevelopmentEnrollmentCloseRunner.requireOfflineConfiguration(context.getEnvironment()));
        var context=application.run(args);
        if (DevelopmentEnrollmentCloseRunner.enabled(context.getEnvironment())) {
            context.close();
        }
    }
}
